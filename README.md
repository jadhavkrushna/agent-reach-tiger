# Agent Reach → Tiger Cloud Signal Tracker

A lightweight time-series pipeline that captures live multi-platform content signals using **Agent Reach** (`github`, `v2ex`, `youtube`, `web`) and stores them in a **Tiger Cloud (TimescaleDB)** hypertable with automatic columnstore compression and a continuous aggregate (`agent_reach_hourly`).

## Architecture

1. **Agent Reach CLI (`agent-reach`)**: Fetches structured JSON signals across platforms (`github-api`, `v2ex-api`, etc.).
2. **Python Collector (`collect.py`)**: Normalizes timestamps, authors, URLs, engagement scores, and raw JSONB metadata, then inserts into PostgreSQL/TimescaleDB via `psycopg`.
3. **Tiger Cloud (`TimescaleDB`)**:
   - `agent_reach_signals`: Hypertable partitioned by `captured_at` with `tsdb.enable_columnstore = true`, `tsdb.segmentby = 'platform'`, `tsdb.orderby = 'captured_at DESC'`, and `tsdb.sparse_index = 'minmax(score)'`.
   - `agent_reach_hourly`: Continuous aggregate using `time_bucket(INTERVAL '1 hour', captured_at)`.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Edit .env with your Tiger Cloud DATABASE_URL
```

Apply the schema in `schema.sql` (or run via Tiger MCP `db_query`), then run:

```bash
python collect.py
```
