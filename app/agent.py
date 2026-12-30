"""Turns a plain-English question into map tool calls using the local LLM."""
import json
import os
import re
import time

import httpx

from app.tools import (
    CATEGORIES,
    DEFAULT_RADIUS,
    MAX_RADIUS,
    clamp_radius,
    count_within,
    find_nearby,
    find_nearest,
    validate_category,
    validate_lat_lon,
)

CATEGORY_LIST = sorted(CATEGORIES)
SUPPORTED_CATEGORIES_TEXT = ", ".join(CATEGORY_LIST)
UNSUPPORTED_CATEGORY_PREFIX = "unsupported category"
MAX_TOOL_CALLS = 4
MAX_RESULT_LIMIT = 20

# Used only when the question names an unsupported place type and mentions no
# supported category, to guarantee no tools are called for such requests.
_UNSUPPORTED_PLACE_RE = re.compile(
    r"\b(restaurants?|cafes?|cafés?|coffee|pizza|fast food|food|bakery|bakeries|pubs?|bars?|"
    r"malls?|shopping|supermarkets?|shops?|stores?|gyms?|cinemas?|movies?|theatres?|theaters?|"
    r"hotels?|motels?)\b",
    re.IGNORECASE,
)
_SUPPORTED_PLACE_RE = re.compile(
    r"\b(schools?|colleges?|hospitals?|pharmacy|pharmacies|chemists?|medicine|medications?|"
    r"banks?|cash|atms?|police)\b",
    re.IGNORECASE,
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "find_nearby",
            "description": (
                "Use when the user wants to see, find, list, or show places of a supported category, "
                "or asks where nearby places are. This is the default tool for finding places. "
                "Returns places with names, distances and coordinates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": CATEGORY_LIST},
                    "lat": {"type": "number", "description": "Latitude of the search point."},
                    "lon": {"type": "number", "description": "Longitude of the search point."},
                    "radius": {
                        "type": "integer",
                        "description": "Search radius in metres (100-10000). Convert km to metres (e.g. 2 km = 2000). Default 5000.",
                    },
                },
                "required": ["category", "lat", "lon"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_nearest",
            "description": (
                "Use ONLY when the user explicitly asks for the 'nearest' or 'closest' place of one category. "
                "Do not use for general searches. Pass radius in metres when the user gives a maximum distance; "
                "returns nothing if no place is within it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": CATEGORY_LIST},
                    "lat": {"type": "number", "description": "Latitude of the search point."},
                    "lon": {"type": "number", "description": "Longitude of the search point."},
                    "radius": {
                        "type": "integer",
                        "description": (
                            "Optional maximum distance in metres (100-10000). Pass whenever the user "
                            "specifies a distance limit (convert km to metres). Omit only if no distance is given."
                        ),
                    },
                },
                "required": ["category", "lat", "lon"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "count_within",
            "description": (
                "Use ONLY when the user explicitly asks 'how many' places there are. "
                "Never use for 'are there any' or for finding, showing, or listing places."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": CATEGORY_LIST},
                    "lat": {"type": "number", "description": "Latitude of the search point."},
                    "lon": {"type": "number", "description": "Longitude of the search point."},
                    "radius": {
                        "type": "integer",
                        "description": "Search radius in metres (100-10000). Convert km to metres (e.g. 2 km = 2000).",
                    },
                },
                "required": ["category", "lat", "lon", "radius"],
            },
        },
    },
]

SYSTEM_PROMPT = (
    f"You are a map assistant. Use tools for nearby place questions about these 6 supported categories only: "
    f"{SUPPORTED_CATEGORIES_TEXT}.\n"
    "Rules:\n"
    "- Unsupported categories (restaurants, cafes, shops, food, etc.): NEVER call a tool and NEVER substitute "
    f"another category. Reply using this exact format: \"That category is not supported. Supported categories: "
    f"{SUPPORTED_CATEGORIES_TEXT}.\"\n"
    "- Use find_nearby when the user wants to see, find, or show places.\n"
    "- Use find_nearest ONLY when the user asks for the 'nearest' or 'closest' place. Pass radius in metres if "
    "a maximum distance is given.\n"
    "- Use count_within ONLY when the user asks 'how many'.\n"
    "- Convert km to metres for radius. Always use the user's given location for lat and lon.\n"
    "You may call tools in multiple steps (at most 4 tool calls total) when needed. "
    "Questions about getting medical help or finding police assistance are nearby place searches: "
    "find them with a tool rather than refusing. "
    "If the question is not about nearby places on the map, say you can only help with nearby place searches."
)


def _unsupported_category_answer() -> str:
    return f"That category is not supported. Supported categories: {SUPPORTED_CATEGORIES_TEXT}."


def _is_pure_unsupported_request(question: str) -> bool:
    return bool(
        _UNSUPPORTED_PLACE_RE.search(question)
        and not _SUPPORTED_PLACE_RE.search(question)
    )


def _chat(messages: list[dict], *, tools: list[dict] | None = None, tool_choice: str | None = None) -> dict:
    payload = {
        "model": os.environ["LLM_MODEL"],
        "messages": messages,
        "reasoning_effort": "none",
        "temperature": 0,
    }
    if tools is not None:
        payload["tools"] = tools
    if tool_choice is not None:
        payload["tool_choice"] = tool_choice
    res = httpx.post(
        os.environ["LLM_BASE_URL"] + "/chat/completions",
        json=payload,
        timeout=180,
    )
    res.raise_for_status()
    return res.json()["choices"][0]["message"]


def _parse_args(raw: str) -> dict | None:
    try:
        value = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _validate_tool_call(name: str, raw_args: str, lat: float, lon: float,
                        caller_radius: int | None) -> tuple[dict | None, str | None]:
    args = _parse_args(raw_args)
    if args is None:
        return None, "invalid JSON arguments"

    raw_category = args.get("category")
    category = validate_category(raw_category)
    if category is None and isinstance(raw_category, str):
        # Accept simple plurals such as "schools" or "pharmacies" of supported categories.
        lowered = raw_category.strip().lower()
        singular = lowered[:-3] + "y" if lowered.endswith("ies") else lowered.rstrip("s")
        category = validate_category(singular)
    if category is None:
        if isinstance(raw_category, str) and raw_category.strip():
            return None, f"{UNSUPPORTED_CATEGORY_PREFIX}: {raw_category.strip()}; supported categories: {SUPPORTED_CATEGORIES_TEXT}"
        return None, f"invalid or missing category; supported categories: {SUPPORTED_CATEGORIES_TEXT}"

    coords = validate_lat_lon(lat, lon)
    if coords is None:
        return None, "invalid location"
    valid_lat, valid_lon = coords

    if name == "find_nearby":
        radius_source = caller_radius if caller_radius is not None else args.get("radius", DEFAULT_RADIUS)
        radius = clamp_radius(radius_source, default=DEFAULT_RADIUS)
        if radius is None:
            return None, "invalid radius"
        return {"category": category, "lat": valid_lat, "lon": valid_lon, "radius": radius}, None

    if name == "find_nearest":
        radius_source = caller_radius if caller_radius is not None else args.get("radius")
        nearest_args = {"category": category, "lat": valid_lat, "lon": valid_lon}
        if radius_source is not None:
            radius = clamp_radius(radius_source, default=MAX_RADIUS)
            if radius is None:
                return None, "invalid radius"
            nearest_args["radius"] = radius
        return nearest_args, None

    if name == "count_within":
        radius_source = caller_radius if caller_radius is not None else args.get("radius")
        radius = clamp_radius(radius_source, default=DEFAULT_RADIUS) if radius_source is not None else None
        if radius is None:
            return None, "invalid or missing radius"
        return {"category": category, "lat": valid_lat, "lon": valid_lon, "radius": radius}, None

    return None, "unknown tool"


def _execute_tool(name: str, args: dict) -> tuple[object, int]:
    if name == "find_nearby":
        places = find_nearby(args["lat"], args["lon"], args["category"], args["radius"], MAX_RESULT_LIMIT)
        return places, len(places)
    if name == "find_nearest":
        place = find_nearest(args["category"], args["lat"], args["lon"], args.get("radius"))
        return place, 1 if place else 0
    if name == "count_within":
        count = count_within(args["category"], args["lat"], args["lon"], args["radius"])
        return count, count
    raise ValueError(f"unknown tool: {name}")


def _compact_place(place: dict) -> dict:
    distance = place.get("distance_m")
    return {
        "name": place.get("name"),
        "distance_m": float(distance) if distance is not None else None,
        "lat": place.get("lat"),
        "lon": place.get("lon"),
    }


def _compact_tool_result(name: str, result: object, result_count: int) -> dict:
    """Compact summary sent to the model; the API response keeps full places."""
    if name == "find_nearby" and isinstance(result, list):
        top = [p for p in result[:3] if isinstance(p, dict)]
        return {"count": result_count, "places": [_compact_place(p) for p in top]}
    if name == "find_nearest":
        items = [result] if isinstance(result, dict) else []
        return {"count": result_count, "places": [_compact_place(p) for p in items[:3]]}
    if name == "count_within":
        return {"count": result_count}
    return {"result": result}


def _fallback_answer(places: list[dict], tool_args: dict | None, steps: list[dict]) -> str:
    if places and tool_args and tool_args.get("category"):
        radius = tool_args.get("radius")
        if radius:
            return f"Showing {len(places)} {tool_args['category']} result(s) within {radius} m."
        return f"Showing {len(places)} {tool_args['category']} result(s)."
    for step in reversed(steps):
        if step["tool"] == "count_within" and isinstance(step.get("arguments"), dict):
            args = step["arguments"]
            if "category" in args:
                return (
                    f"Found {step.get('result_count', 0)} {args.get('category', 'place')} result(s) "
                    f"within {args.get('radius', DEFAULT_RADIUS)} m."
                )
    if tool_args and tool_args.get("category") and not places:
        radius = tool_args.get("radius")
        if radius:
            return f"No {tool_args['category']} results found within {radius} m."
        return f"No {tool_args['category']} results found nearby."
    return _unsupported_category_answer()


def _response(answer: str | None, places: list[dict], tool_args: dict | None, steps: list[dict]) -> dict:
    payload = {"answer": answer, "places": places, "steps": steps}
    if tool_args is not None:
        payload["tool_args"] = tool_args
    return payload


def _append_tool_message(messages: list[dict], tool_call_id: object, payload: dict) -> None:
    messages.append({
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json.dumps(payload, default=str),
    })


def _final_response_without_tools(messages: list[dict], places: list[dict],
                                  last_tool_args: dict | None, steps: list[dict]) -> dict:
    try:
        final = _chat(messages, tools=None, tool_choice=None)
        answer = final.get("content")
    except Exception:
        answer = None
    if not isinstance(answer, str) or not answer.strip():
        answer = _fallback_answer(places, last_tool_args, steps)
    return _response(answer, places, last_tool_args, steps)


def ask(question: str, lat: float, lon: float, radius: int | None = None) -> dict:
    if _is_pure_unsupported_request(question):
        return _response(_unsupported_category_answer(), [], None, [])

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"User location: lat={lat}, lon={lon}. Question: {question}"},
    ]
    steps: list[dict] = []
    places: list[dict] = []
    last_tool_args: dict | None = None
    seen_calls: set[tuple[str, str]] = set()
    invalid_arg_count = 0

    for _ in range(MAX_TOOL_CALLS + 1):
        try:
            message = _chat(messages, tools=TOOLS, tool_choice="auto")
        except Exception:
            if steps:
                return _response(_fallback_answer(places, last_tool_args, steps), places, last_tool_args, steps)
            return _response("I couldn't process that request right now. Try again.", [], None, steps)

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            answer = message.get("content")
            if not isinstance(answer, str) or not answer.strip():
                answer = _fallback_answer(places, last_tool_args, steps)
            return _response(answer, places, last_tool_args, steps)

        messages.append({
            "role": "assistant",
            "content": message.get("content"),
            "tool_calls": tool_calls,
        })

        budget_hit = False
        stop_loop = False
        answered_indices: set[int] = set()
        for idx, call in enumerate(tool_calls):
            if len(steps) >= MAX_TOOL_CALLS:
                budget_hit = True
                break

            function = call.get("function") or {}
            name = function.get("name") or ""
            raw_args = function.get("arguments") or "{}"
            validated, error = _validate_tool_call(name, raw_args, lat, lon, radius)

            if error is not None and error.startswith(UNSUPPORTED_CATEGORY_PREFIX):
                # Model tried to call a tool for an unsupported category: execute
                # nothing, record no tool steps, and state supported categories.
                return _response(_unsupported_category_answer(), [], None, [])

            if error is None and validated is not None:
                signature = (name, json.dumps(validated, sort_keys=True))
                if signature in seen_calls:
                    # Repeated tool call: do not execute again, stop the loop.
                    stop_loop = True
                    _append_tool_message(messages, call.get("id"), {"error": "Repeated tool call skipped."})
                    answered_indices.add(idx)
                    break
                seen_calls.add(signature)

            step = {
                "tool": name,
                "arguments": validated if validated is not None else {"raw": raw_args},
                "result_count": 0,
                "time": 0.0,
            }
            started = time.perf_counter()
            if error is not None:
                invalid_arg_count += 1
                result_payload = {"error": error}
            else:
                try:
                    result, result_count = _execute_tool(name, validated)  # type: ignore[arg-type]
                    step["result_count"] = result_count
                    result_payload = _compact_tool_result(name, result, result_count)

                    if name == "find_nearby":
                        places = list(result) if isinstance(result, list) else []
                        last_tool_args = {
                            "category": validated["category"],
                            "radius": validated["radius"],
                        }
                    elif name == "find_nearest":
                        if isinstance(result, dict):
                            places = [result]
                        else:
                            places = []
                        last_tool_args = {"category": validated["category"]}
                        if "radius" in validated:
                            last_tool_args["radius"] = validated["radius"]
                    elif name == "count_within":
                        last_tool_args = {
                            "category": validated["category"],
                            "radius": validated["radius"],
                        }
                except Exception:
                    result_payload = {"error": "tool execution failed"}
            step["time"] = round(time.perf_counter() - started, 4)
            steps.append(step)

            _append_tool_message(messages, call.get("id"), result_payload)
            answered_indices.add(idx)

            if invalid_arg_count >= 2:
                # Second invalid argument: stop the loop.
                stop_loop = True
                break

        if budget_hit or stop_loop or len(steps) >= MAX_TOOL_CALLS:
            # Chat completions require every assistant tool_call to have a matching
            # tool message before another request.
            for idx, call in enumerate(tool_calls):
                if idx not in answered_indices:
                    _append_tool_message(messages, call.get("id"), {"error": "Tool call skipped."})
            return _final_response_without_tools(messages, places, last_tool_args, steps)

    return _response(_fallback_answer(places, last_tool_args, steps), places, last_tool_args, steps)
