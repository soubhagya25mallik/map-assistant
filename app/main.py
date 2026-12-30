from fastapi import FastAPI, Query

from app.agent import ask
from app.tools import find_nearby

app = FastAPI(title="Map Assistant")


@app.get("/nearby")
def nearby(
    category: str,
    lat: float = Query(22.5958, ge=-90, le=90),
    lon: float = Query(88.2636, ge=-180, le=180),
    radius: int = Query(1000, gt=0, le=10000),
    limit: int = Query(20, gt=0, le=100),
):
    return find_nearby(lat, lon, category, radius, limit)


@app.get("/ask")
def ask_question(
    q: str = Query(min_length=3, max_length=300),
    lat: float = Query(22.5958, ge=-90, le=90),
    lon: float = Query(88.2636, ge=-180, le=180),
    radius: int | None = Query(None, ge=100, le=10000),
):
    return ask(q, lat, lon, radius)
