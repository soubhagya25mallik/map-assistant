"""Load public OpenStreetMap points for the Howrah area into PostGIS."""
import os

import httpx
import psycopg
from dotenv import load_dotenv

load_dotenv()

BBOX = "22.45,88.24,22.70,88.48"  # south,west,north,east
QUERY = f"""
[out:json][timeout:60];
node["amenity"~"^(school|college|hospital|pharmacy|bank|police)$"]({BBOX});
out;
"""

res = httpx.post("https://overpass-api.de/api/interpreter", data={"data": QUERY},
                 headers={"User-Agent": "map-assistant-portfolio/0.1"}, timeout=90)
res.raise_for_status()
rows = [(e["id"], e["tags"].get("name"), e["tags"]["amenity"], e["lon"], e["lat"])
        for e in res.json()["elements"]]

with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as conn:
    conn.cursor().executemany(
        """INSERT INTO places (osm_id, name, category, geom)
           VALUES (%s, %s, %s, ST_MakePoint(%s, %s)::geography)
           ON CONFLICT (osm_id) DO UPDATE
           SET name = EXCLUDED.name, category = EXCLUDED.category,
               geom = EXCLUDED.geom""",
        rows,
    )
print(f"Loaded {len(rows)} places")
