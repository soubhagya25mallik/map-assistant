# Map Assistant

Map Assistant lets you ask about places in the Howrah area in plain
English. A local LLM picks the right search tool, your code validates
it, and PostGIS finds the results, shown on an Angular map. It can
handle some two-step questions, and no paid LLM API is needed.

## Example questions

- I need medicine nearby
- Colleges within 3 km of me
- How many hospitals are within 2 km and which one is closest?

## Screenshots

Screenshots are in 
![Map showing nearby pharmacies](docs/map.png)
![Agent steps for a two-step question](docs/steps.png)

## Setup

### 1. Start PostGIS

```powershell
docker compose up -d
```

Docker Compose starts `postgis/postgis:16-3.4` on `127.0.0.1:5433` with database `mapdb` and runs `db/init.sql`.

### 2. Set up the Python environment

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

### 3. Install Ollama and pull the model

Install [Ollama](https://ollama.com/), then pull the configured model:

```powershell
ollama pull qwen3.5:4b
```

The default LLM settings in `.env.example` are:

- `LLM_BASE_URL=http://localhost:11434/v1`
- `LLM_MODEL=qwen3.5:4b`

### 4. Load map data

```powershell
.venv\Scripts\python scripts\load_osm.py
```

This loads public OpenStreetMap amenity nodes (`school`, `college`, `hospital`, `pharmacy`, `bank`, `police`) for the Howrah bounding box `22.53,88.24,22.65,88.35` via Overpass and upserts them into PostGIS.

### 5. Run the API

```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
```

- Open http://localhost:8000/docs and try `/nearby` with `category=school`.

### 6. Run the web app

```powershell
cd web
npm install
npm start
```

The Angular dev server uses `web/proxy.conf.json` to proxy `/ask` and `/nearby` to `http://localhost:8000`.

### Without Docker

- Create a `mapdb` database in a local PostgreSQL with PostGIS.
- Run `db/init.sql` in it.
- Adjust port/password/URLs in `.env` as needed.

## Eval results

The eval script (`scripts/run_evals.py`) sends 18 fixed questions to `GET /ask` and checks tool sequence and arguments.

Latest recorded run (local API + Ollama):

- Model: `qwen3.5:4b`
- Passed: 16/18
- Median response time: 15.8s (range 2.2s–24.4s)
- Failures:
  - `My child has a high fever, where do we go?` — expected `find_nearby`, got `find_nearest`
  - `hosptial near me` — expected `find_nearby`, got `find_nearest`

## Notes

- Supported categories: `school`, `college`, `hospital`, `pharmacy`, `bank`, `police`.
- The API connects using `DATABASE_URL` (intended read-only `reader` role), and map SQL is parameterized.
- `/ask` and `/nearby` default to lat `22.5958`, lon `88.2636` when coordinates are not provided.
- Data coverage depends on the loaded public OSM data for the configured Howrah bounding box.

## Data/license note

Map data © OpenStreetMap contributors (ODbL). This project uses only public OpenStreetMap data.
