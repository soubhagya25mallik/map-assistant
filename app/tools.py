"""Map tools. The API and agent call these; all SQL is parameterised."""
import math
import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

CATEGORIES = {"school", "college", "hospital", "pharmacy", "bank", "police"}
MIN_RADIUS = 100
MAX_RADIUS = 10000
DEFAULT_RADIUS = 5000

FIND_NEARBY_SQL = """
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

FIND_NEAREST_SQL = """
SELECT name, category,
       ST_Y(geom::geometry) AS lat,
       ST_X(geom::geometry) AS lon,
       round(ST_Distance(geom, p.pt)) AS distance_m
FROM places,
     (SELECT ST_MakePoint(%(lon)s, %(lat)s)::geography AS pt) AS p
WHERE category = %(category)s AND ST_DWithin(geom, p.pt, %(radius)s)
ORDER BY distance_m
LIMIT 1
"""

COUNT_WITHIN_SQL = """
SELECT COUNT(*) AS count
FROM places,
     (SELECT ST_MakePoint(%(lon)s, %(lat)s)::geography AS pt) AS p
WHERE category = %(category)s AND ST_DWithin(geom, p.pt, %(radius)s)
"""


def _connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def validate_category(category: object) -> str | None:
    if not isinstance(category, str):
        return None
    category = category.strip().lower()
    return category if category in CATEGORIES else None


def validate_lat_lon(lat: object, lon: object) -> tuple[float, float] | None:
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return None
    if not (-90 <= lat_f <= 90 and -180 <= lon_f <= 180):
        return None
    return lat_f, lon_f


def clamp_radius(value: object, default: int = DEFAULT_RADIUS) -> int | None:
    if value is None:
        return default
    try:
        radius = int(value)
    except (TypeError, ValueError):
        return None
    return min(max(radius, MIN_RADIUS), MAX_RADIUS)


def find_nearby(lat: float, lon: float, category: str,
                radius: int = 1000, limit: int = 20) -> list[dict]:
    params = dict(lat=lat, lon=lon, category=category,
                  radius=radius, limit=limit)
    with _connect() as conn:
        return conn.execute(FIND_NEARBY_SQL, params).fetchall()


def find_nearest(category: str, lat: float, lon: float,
                 radius: int | None = None) -> dict | None:
    params = dict(lat=lat, lon=lon, category=category,
                  radius=MAX_RADIUS if radius is None else radius)
    with _connect() as conn:
        row = conn.execute(FIND_NEAREST_SQL, params).fetchone()
        return dict(row) if row else None


def count_within(category: str, lat: float, lon: float, radius: int) -> int:
    params = dict(lat=lat, lon=lon, category=category, radius=radius)
    with _connect() as conn:
        row = conn.execute(COUNT_WITHIN_SQL, params).fetchone()
        return int(row["count"]) if row else 0
