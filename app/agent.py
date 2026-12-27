"""Turns a plain-English question into a find_nearby call using the local LLM."""
import json
import os

import httpx

from app.tools import find_nearby

CATEGORIES = ["school", "college", "hospital", "pharmacy", "bank", "police"]

TOOL = {
    "type": "function",
    "function": {
        "name": "find_nearby",
        "description": "Find places of one category near the user.",
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": CATEGORIES},
                "radius": {"type": "integer", "description": "metres, default 5000"},
            },
            "required": ["category"],
        },
    },
}


def ask(question: str, lat: float, lon: float) -> dict:
    res = httpx.post(
        os.environ["LLM_BASE_URL"] + "/chat/completions",
        json={
            "model": os.environ["LLM_MODEL"],
            "messages": [
                {"role": "system", "content": "Call find_nearby for questions about "
                 "nearby places. Otherwise say you can only search nearby places."},
                {"role": "user", "content": question},
            ],
            "tools": [TOOL],
            "reasoning_effort": "none",
            "temperature": 0,
        },
        timeout=180,
    )
    res.raise_for_status()
    message = res.json()["choices"][0]["message"]

    if not message.get("tool_calls"):
        return {"answer": message.get("content"), "places": []}

    # Never trust model output: validate it before querying.
    try:
        args = json.loads(message["tool_calls"][0]["function"]["arguments"])
        category = args["category"]
        radius = min(max(int(args.get("radius") or 5000), 100), 10000)
    except (ValueError, KeyError, TypeError):
        category = None
    if category not in CATEGORIES:
        return {"answer": "I couldn't understand that. Try rephrasing.", "places": []}

    places = find_nearby(lat, lon, category, radius)
    return {
        # the search returns at most 20 places
        "answer": f"Showing {len(places)} {category} result(s) within {radius} m.",
        "tool_args": {"category": category, "radius": radius},
        "places": places,
    }
