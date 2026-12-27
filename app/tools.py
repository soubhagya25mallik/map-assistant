"""Map tools. The API calls these now; the LLM agent will call them next."""
import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

SQL = """
SELECT name, category,
       ST_Y(geom::geometry) AS lat,
       ST_X(geom::geometry) AS lon,
       round(ST_Distance(geom, p.pt)) AS distance_m
FROM places,
     (SELECT ST_MakePoint(%(lon)s, %(lat)s)::geography AS pt) AS p
WHERE category = %(category)s AND ST_DWithin(geom, p.pt, %(radius)s)
ORDER BY distance_m
LIMIT %(limit)s
"""


def find_nearby(lat: float, lon: float, category: str,
                radius: int = 1000, limit: int = 20) -> list[dict]:
    params = dict(lat=lat, lon=lon, category=category,
                  radius=radius, limit=limit)
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        return conn.execute(SQL, params).fetchall()
