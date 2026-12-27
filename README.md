# Map Assistant

Ask questions about a map. Step 1: data and a nearby-search API.

## Run (Windows PowerShell, with Docker Desktop running)

    docker compose up -d
    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    copy .env.example .env
    .venv\Scripts\python scripts\load_osm.py
    .venv\Scripts\python -m uvicorn app.main:app --reload

Open http://localhost:8000/docs and try /nearby with category = school.

Without Docker: create a `mapdb` database in a local PostgreSQL that has
PostGIS, run db/init.sql in it, and fix the port and password in .env.

Map data © OpenStreetMap contributors (ODbL).
