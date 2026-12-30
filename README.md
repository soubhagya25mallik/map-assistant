# Map Assistant

A small map question-answering app that uses a local LLM to turn plain-English place questions into parameterized PostGIS queries over public OpenStreetMap data.

## Features (from code)

- FastAPI service (`app/main.py`) with two endpoints:
  - `GET /nearby`: direct nearby-place lookup by `category`, `lat`, `lon`, `radius`, `limit`.
  - `GET /ask`: natural-language question endpoint that passes the question plus location/radius to the agent.
- LLM-backed agent (`app/agent.py`) that calls an OpenAI-compatible chat completions API (`LLM_BASE_URL`, `LLM_MODEL`) and may use map tools.
- Three map tools (`app/tools.py`):
  - `find_nearby`: returns places (name, category, lat/lon, distance) within a radius.
  - `find_nearest`: returns the nearest place, optionally within a radius.
  - `count_within`: returns the number of matching places within a radius.
- Supported place categories only: `school`, `college`, `hospital`, `pharmacy`, `bank`, `police`.
- Input/argument validation in code: category validation, lat/lon validation, radius clamped to 100–10000 m, default radius 5000 m where applicable.
- Agent guardrails in code: unsupported-category requests return a fixed supported-category message (no tool call for pure unsupported requests), repeated tool calls are skipped, invalid tool arguments are limited, and tool-call budget is capped (`MAX_TOOL_CALLS = 4`).
- PostGIS storage (`db/init.sql`) with a `places` table (`osm_id`, `name`, `category`, geography point), GiST index, and a read-only `reader` role with `SELECT` on `places`.
- OSM loader (`scripts/load_osm.py`) that fetches public OpenStreetMap amenity nodes (school/college/hospital/pharmacy/bank/police) for the Howrah bbox `22.53,88.24,22.65,88.35` via Overpass and upserts them into PostGIS.
- Eval script (`scripts/run_evals.py`) that runs a fixed set of `/ask` questions and checks expected tool sequence and arguments.
- Angular web client in `web/` (Leaflet map UI) that calls `/ask`.

## Architecture

```mermaid
flowchart LR
    U[User] --> W[Angular web client / HTTP client]
    W -->|GET /ask?q=...&lat&lon&radius| API[FastAPI app]
    W -->|GET /nearby?category=...| API

    API -->|/ask| AGENT[Agent\napp/agent.py]
    API -->|/nearby| TOOLS[Map tools\napp/tools.py]

    AGENT -->|chat/completions| LLM[Local LLM\nOpenAI-compatible API\nLLM_MODEL from .env]
    AGENT -->|validated tool calls| TOOLS

    TOOLS -->|parameterized SQL\nread-only DATABASE_URL| DB[(PostGIS\nplaces table)]
    DB -->|rows/count| TOOLS
    TOOLS --> AGENT
    AGENT -->|answer + places + steps| API

    OSM[Public OpenStreetMap\nOverpass API] -->|load_osm.py\nADMIN_DATABASE_URL| DB
```

## Setup (from repository files)

### With Docker (Windows PowerShell)

```powershell
docker compose up -d
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python scripts\load_osm.py
.venv\Scripts\python -m uvicorn app.main:app --reload
```

- Open http://localhost:8000/docs and try `/nearby` with `category=school`.
- Docker Compose starts `postgis/postgis:16-3.4` on `127.0.0.1:5433` with database `mapdb` and runs `db/init.sql`.

### Without Docker

- Create a `mapdb` database in a local PostgreSQL with PostGIS.
- Run `db/init.sql` in it.
- Adjust port/password/URLs in `.env` as needed.

### Environment (.env.example)

- `ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5433/mapdb` (used by OSM loader)
- `DATABASE_URL=postgresql://reader:reader@localhost:5433/mapdb` (used by API/tools; read-only role)
- `LLM_BASE_URL=http://localhost:11434/v1`
- `LLM_MODEL=qwen3.5:4b`

## Eval results

The eval script (`scripts/run_evals.py`) sends 18 fixed questions to `GET /ask` (default `http://localhost:8000/ask`) and checks tool sequence and arguments.

Model used by config (`.env.example`): `qwen3.5:4b` (local OpenAI-compatible endpoint).

Recorded run:

```text
PS D:\Portfolio\map-assistant> .venv\Scripts\python scripts\run_evals.py
PASS  25.9s  200  I need medicine nearby
      tool_args={'category': 'pharmacy', 'radius': 5000} steps=['find_nearby']
PASS   6.5s  200  What's the weather?
      tool_args={} steps=[]
PASS  17.7s  200  Which hospitals are within 8 km?
      tool_args={'category': 'hospital', 'radius': 8000} steps=['find_nearby']
PASS  14.6s  200  Show schools within 2000 metres
      tool_args={'category': 'school', 'radius': 2000} steps=['find_nearby']
PASS  16.2s  200  Where can I withdraw cash?
      tool_args={'category': 'bank', 'radius': 5000} steps=['find_nearby']
PASS  14.9s  200  I want to report a theft
      tool_args={'category': 'police', 'radius': 1000} steps=['find_nearby']
PASS  14.3s  200  Colleges within 3 km of me
      tool_args={'category': 'college', 'radius': 3000} steps=['find_nearby']
FAIL  14.4s  200  My child has a high fever, where do we go?
      tool_args={'category': 'hospital'} steps=['find_nearest']
      reasons: tool sequence ['find_nearest'] != ['find_nearby']
PASS   7.6s  200  Tell me a joke
      tool_args={} steps=[]
PASS   2.5s  200  Any restaurants around?
      tool_args={} steps=[]
PASS  21.4s  200  How many hospitals are within 2 km and which one is closest?
      tool_args={'category': 'hospital', 'radius': 2000} steps=['count_within', 'find_nearest']
PASS  14.2s  200  Are there any banks within 1 km? If so, show the nearest one.
      tool_args={'category': 'bank', 'radius': 1000} steps=['find_nearest']
PASS  14.4s  200  How many pharmacies are within 1500 m?
      tool_args={'category': 'pharmacy', 'radius': 1500} steps=['count_within']
PASS  14.9s  200  Nearest hospital within 3 km
      tool_args={'category': 'hospital', 'radius': 3000} steps=['find_nearest']
PASS   2.2s  200  Where can I find cafes nearby?
      tool_args={} steps=[]
PASS  14.8s  200  hosptial near me
      tool_args={'category': 'hospital', 'radius': 5000} steps=['find_nearby']
PASS  16.6s  200  आस-पास कोई अस्पताल है?
      tool_args={'category': 'hospital', 'radius': 5000} steps=['find_nearby']
PASS  14.8s  200  কাছাকাছি ওষুধের দোকান কোথায়?
      tool_args={'category': 'pharmacy', 'radius': 5000} steps=['find_nearby']

Accuracy: 17/18 (94%)
```

- Test cases: 18.
- Result: 17/18 passed (94%).
- Response times in this run: 2.2s to 25.9s per case (14.8s median).

## Known limitations (from code/eval)

- Only 6 categories are supported (`school`, `college`, `hospital`, `pharmacy`, `bank`, `police`); unsupported category requests are rejected by the agent.
- Data coverage depends on what was loaded by `scripts/load_osm.py` (public OSM amenity nodes in the configured Howrah bounding box).
- The agent depends on a local OpenAI-compatible LLM (`LLM_BASE_URL`/`LLM_MODEL`); response times in the recorded eval run ranged from 2.2s to 25.9s.
- The recorded eval run has 1 failing case: “My child has a high fever, where do we go?” returned `find_nearest` but the eval expected `find_nearby`.
- `/ask` and `/nearby` default to a fixed location (lat 22.5958, lon 88.2636) when coordinates are not provided; the web UI also starts at this location.
- The database setup is for local development (docker-compose/init.sql use local development credentials; `init.sql` notes passwords should be changed before hosting).
- The API connects using the configured `DATABASE_URL` (intended read-only `reader` role); map SQL is parameterized.

## Data/license note

Map data © OpenStreetMap contributors (ODbL). This project uses only public OpenStreetMap data.
