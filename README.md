# Map Assistant
 
Map Assistant lets you ask about places in the Howrah and Kolkata area in plain
English. A local LLM picks the right search tool, your code validates
it, and PostGIS finds the results, shown on an Angular map. It can
handle some two-step questions, and no paid LLM API is needed.
 
## Example questions
 
- I need medicine nearby
- Colleges within 3 km of me
- How many hospitals are within 2 km and which one is closest?
 
## Screenshots
 
![Map showing nearby pharmacies](docs/map.png)
![Agent steps for a two-step question](docs/steps.png)
 
## How it works
 
```mermaid
flowchart LR
    U[User] --> W[Angular + Leaflet]
    W -->|GET /ask| API[FastAPI]
    API --> A[Agent]
    A <-->|tool calls| LLM[Local LLM in Ollama]
    A -->|validated arguments| T[Map tools]
    T -->|parameterized SQL, read-only| DB[(PostGIS)]
    OSM[OpenStreetMap] -->|load_osm.py| DB
```
 
The model chooses one of three tools (`find_nearby`, `find_nearest`, `count_within`). Python validates the arguments before any query runs, with at most 4 tool calls per question.
 
## Prerequisites
 
Git, Docker Desktop, Python 3.12, Node.js (LTS) and Ollama.
 
```powershell
git clone https://github.com/soubhagya25mallik/map-assistant
cd map-assistant
```
 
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
 
This loads public OpenStreetMap places (points and building outlines) in these categories: `school`, `college`, `hospital`, `pharmacy`, `bank`, `police`, for the Howrah–Kolkata bounding box `22.45,88.24,22.70,88.48` via Overpass and replaces the table in PostGIS.
 
### 5. Run the API
 
```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
```
 
- Open http://localhost:8000/docs and try `/nearby` with `category=school`.
 
### 6. Run the web app
 
Open a second terminal and leave the API running. When it starts, visit http://localhost:4200.
 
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
- Data coverage depends on the loaded public OSM data for the configured Howrah–Kolkata bounding box.
 
## Known limitations
 
- Answers typically take about 16 seconds on a laptop with a 4 GB GPU.
- Distances are straight-line, not road distance.
- OpenStreetMap may have missing or outdated places.
- Lists show at most 20 places.
- The model sometimes picks the nearest place when a list was expected.
- It runs locally; there is no hosted demo.
 
## Data/license note
 
Map data © OpenStreetMap contributors (ODbL). This project uses only public OpenStreetMap data.
 