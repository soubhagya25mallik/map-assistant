"""Load public OpenStreetMap places (points and building outlines) into PostGIS."""
import os

import httpx
import psycopg
from dotenv import load_dotenv

load_dotenv()

BBOX = "22.45,88.24,22.70,88.48"  # south,west,north,east
# nwr = nodes, ways and relations; "out center" gives outlines a centre point
QUERY = f"""
[out:json][timeout:90];
nwr["amenity"~"^(school|college|hospital|pharmacy|bank|police)$"]({BBOX});
out center;
"""

res = httpx.post("https://overpass-api.de/api/interpreter", data={"data": QUERY},
                 headers={"User-Agent": "map-assistant-portfolio/0.1"}, timeout=120)
res.raise_for_status()

# node, way and relation ids can collide, so fold the type into the key
TYPE = {"node": 1, "way": 2, "relation": 3}
rows = []
for e in res.json()["elements"]:
    point = e.get("center", e)
    rows.append((e["id"] * 10 + TYPE[e["type"]], e.get("tags", {}).get("name"),
                 e["tags"]["amenity"], point["lon"], point["lat"]))
if not rows:
    raise SystemExit("No data returned; existing table left unchanged.")

with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as conn:
    conn.execute("DELETE FROM places")  # same transaction as the insert
    conn.cursor().executemany(
        """INSERT INTO places (osm_id, name, category, geom)
           VALUES (%s, %s, %s, ST_MakePoint(%s, %s)::geography)""",
        rows,
    )
print(f"Loaded {len(rows)} places")
