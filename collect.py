"""Collect multi-platform signals via Agent Reach and store them in Tiger Cloud (TimescaleDB)."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
import psycopg


DEFAULT_SOURCES = [
    ("github", ["github", "search", "timescaledb", "--limit", "5", "--backend", "github-api"], "timescaledb"),
    ("v2ex", ["v2ex", "hot", "--limit", "5"], "hot"),
]


def run_agent_reach(args: list[str]) -> dict[str, Any]:
    """Execute `agent-reach` CLI and parse its single-line JSON output."""
    proc = subprocess.run(
        ["agent-reach", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    output = (proc.stdout or "").strip()
    if not output:
        raise RuntimeError(f"agent-reach returned empty output (rc={proc.returncode}): {proc.stderr.strip()}")
    # Find the JSON line in case extra status lines precede it
    for line in reversed(output.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise RuntimeError(f"Could not parse JSON from agent-reach output: {output[:300]}")


def extract_score(item: dict[str, Any]) -> float:
    """Extract a numeric engagement score (stars, replies, views) from raw metadata."""
    raw = item.get("raw") or {}
    for key in ("stargazers_count", "replies", "views", "score", "likes"):
        val = raw.get(key)
        if isinstance(val, (int, float)):
            return float(val)
    return 0.0


def normalize_items(platform: str, topic: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert Agent Reach items into rows ready for `agent_reach_signals`."""
    if not payload.get("ok"):
        err = payload.get("error") or {}
        print(f"[warn] {platform} ({topic}) failed: {err.get('code')} - {err.get('message')}")
        return []

    now = datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    for item in payload.get("items") or []:
        url = str(item.get("url") or "")
        item_id = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] if url else hashlib.sha1(
            str(item.get("title") or "").encode("utf-8")
        ).hexdigest()[:16]
        rows.append({
            "captured_at": now,
            "platform": platform,
            "query_topic": topic,
            "item_id": item_id,
            "title": str(item.get("title") or "(untitled)")[:500],
            "author": item.get("author"),
            "url": url,
            "published_at": item.get("published_at"),
            "score": extract_score(item),
            "raw_meta": json.dumps(item.get("raw") or {}, ensure_ascii=False),
        })
    return rows


def insert_rows(conn: psycopg.Connection, rows: list[dict[str, Any]]) -> int:
    """Insert normalized signal rows into the TimescaleDB hypertable."""
    if not rows:
        return 0
    sql = """
        INSERT INTO agent_reach_signals
            (captured_at, platform, query_topic, item_id, title, author, url, published_at, score, raw_meta)
        VALUES
            (%(captured_at)s, %(platform)s, %(query_topic)s, %(item_id)s, %(title)s, %(author)s, %(url)s, %(published_at)s, %(score)s, %(raw_meta)s::jsonb)
        ON CONFLICT (platform, item_id, captured_at) DO NOTHING;
    """
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def print_report(conn: psycopg.Connection) -> None:
    """Print summary analytics from the TimescaleDB hypertable."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT platform, COUNT(*) AS total_signals, ROUND(AVG(score)::numeric, 1) AS avg_score, MAX(score) AS max_score
            FROM agent_reach_signals
            GROUP BY platform
            ORDER BY total_signals DESC;
        """)
        print("\n=== Tiger Cloud Hypertable Summary (agent_reach_signals) ===")
        for platform, total, avg_s, max_s in cur.fetchall():
            print(f"- {platform}: {total} signals | avg_score={avg_s} | max_score={max_s}")

        cur.execute("""
            SELECT platform, title, score, captured_at
            FROM agent_reach_signals
            ORDER BY captured_at DESC, score DESC
            LIMIT 6;
        """)
        print("\n=== Latest Captured Signals ===")
        for platform, title, score, ts in cur.fetchall():
            print(f"[{platform}] ({score:.0f}) {title[:80]} @ {ts.isoformat()}")


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Collect Agent Reach signals into Tiger Cloud TimescaleDB.")
    parser.add_argument("--report-only", action="store_true", help="Only query and print the Tiger Cloud summary.")
    args = parser.parse_args()

    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is not set. Copy .env.example to .env and add your Tiger Cloud URL.")

    all_rows: list[dict[str, Any]] = []
    if not args.report_only:
        for platform, cli_args, topic in DEFAULT_SOURCES:
            print(f"Fetching {platform} ({topic}) via agent-reach...")
            payload = run_agent_reach(cli_args)
            rows = normalize_items(platform, topic, payload)
            print(f"  -> {len(rows)} signals parsed")
            all_rows.extend(rows)

    with psycopg.connect(dsn) as conn:
        if all_rows:
            inserted = insert_rows(conn, all_rows)
            print(f"\nInserted {inserted} rows into Tiger Cloud hypertable `agent_reach_signals`.")
        print_report(conn)


if __name__ == "__main__":
    main()
