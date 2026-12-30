"""Unit tests for agent guard logic, compact results and find_nearest radius.

Run with: .venv\\Scripts\\python -m unittest discover -s tests
"""
import json
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from app import agent
from app import tools


def _tool_message(name: str, args: dict | str, call_id: str = "call_1") -> dict:
    raw = args if isinstance(args, str) else json.dumps(args)
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": raw},
        }],
    }


def _text_message(text: str) -> dict:
    return {"role": "assistant", "content": text}


def _assert_tool_protocol_complete(test: unittest.TestCase, messages: list[dict]) -> None:
    """Every assistant tool_call in messages must be followed by a matching tool message."""
    for i, msg in enumerate(messages):
        if msg.get("role") != "assistant":
            continue
        expected_ids = {tc.get("id") for tc in (msg.get("tool_calls") or [])}
        if not expected_ids:
            continue
        got_ids = set()
        j = i + 1
        while j < len(messages) and messages[j].get("role") == "tool":
            got_ids.add(messages[j].get("tool_call_id"))
            j += 1
        test.assertEqual(got_ids, expected_ids)


def _sample_place(idx: int) -> dict:
    return {
        "name": f"School {idx}",
        "category": "school",
        "lat": 22.59 + idx * 0.001,
        "lon": 88.26 + idx * 0.001,
        "distance_m": Decimal(100 + idx * 50),
        "extra": f"unused-{idx}",
    }


class FindNearestTests(unittest.TestCase):
    def test_tools_find_nearest_uses_radius_and_returns_none(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        ctx.__exit__.return_value = False
        with patch.object(tools, "_connect", return_value=ctx):
            self.assertIsNone(tools.find_nearest("hospital", 22.6, 88.26, radius=1500))
            _, params = conn.execute.call_args[0]
            self.assertEqual(params["radius"], 1500)

            self.assertIsNone(tools.find_nearest("hospital", 22.6, 88.26))
            _, params = conn.execute.call_args[0]
            self.assertEqual(params["radius"], tools.MAX_RADIUS)

    def test_agent_find_nearest_passes_model_radius_and_empty_result(self):
        responses = [
            _tool_message("find_nearest", {"category": "hospital", "radius": 2000}),
            _text_message("No hospital within 2000 m."),
        ]
        captured_messages = []

        def fake_chat(messages, **kwargs):
            captured_messages.append(list(messages))
            return responses.pop(0)

        with patch.object(agent, "_chat", side_effect=fake_chat), \
                patch.object(agent, "find_nearest", return_value=None) as mock_nearest:
            res = agent.ask("Nearest hospital within 2 km", 22.59, 88.26)

        mock_nearest.assert_called_once_with("hospital", 22.59, 88.26, 2000)
        self.assertEqual(res["places"], [])
        self.assertEqual(res["tool_args"], {"category": "hospital", "radius": 2000})
        tool_msgs = [m for m in captured_messages[-1] if m.get("role") == "tool"]
        self.assertEqual(json.loads(tool_msgs[0]["content"]), {"count": 0, "places": []})

    def test_agent_find_nearest_defaults_to_none_radius_and_caller_override(self):
        with patch.object(agent, "find_nearest", return_value=None) as mock_nearest:
            validated, err = agent._validate_tool_call(
                "find_nearest", '{"category": "hospital"}', 22.59, 88.26, None
            )
            self.assertIsNone(err)
            self.assertNotIn("radius", validated)
            agent._execute_tool("find_nearest", validated)
            mock_nearest.assert_called_once_with("hospital", 22.59, 88.26, None)

            # Caller slider override applies to find_nearest too.
            validated, err = agent._validate_tool_call(
                "find_nearest", '{"category": "hospital", "radius": 3000}', 22.59, 88.26, 800
            )
            self.assertIsNone(err)
            self.assertEqual(validated["radius"], 800)


class CompactResultTests(unittest.TestCase):
    def test_model_gets_top_3_compact_places_while_api_gets_all(self):
        all_places = [_sample_place(i) for i in range(7)]
        seen_messages = []
        responses = [
            _tool_message("find_nearby", {"category": "school", "radius": 3000}),
            _text_message("Here are some schools."),
        ]

        def fake_chat(messages, **kwargs):
            seen_messages.append(list(messages))
            return responses.pop(0)

        with patch.object(agent, "_chat", side_effect=fake_chat), \
                patch.object(agent, "find_nearby", return_value=all_places):
            res = agent.ask("Show schools within 3 km", 22.59, 88.26)

        self.assertEqual(len(res["places"]), 7)
        self.assertEqual(res["steps"][0]["result_count"], 7)
        self.assertEqual(res["tool_args"], {"category": "school", "radius": 3000})

        tool_msgs = [m for m in seen_messages[-1] if m.get("role") == "tool"]
        compact = json.loads(tool_msgs[0]["content"])
        self.assertEqual(compact["count"], 7)
        self.assertEqual(len(compact["places"]), 3)
        self.assertEqual([p["name"] for p in compact["places"]], ["School 0", "School 1", "School 2"])
        for p in compact["places"]:
            self.assertEqual(set(p.keys()), {"name", "distance_m", "lat", "lon"})
            self.assertIsInstance(p["distance_m"], float)

    def test_count_within_compact_payload(self):
        payload = agent._compact_tool_result("count_within", 42, 42)
        self.assertEqual(payload, {"count": 42})


class StopConditionTests(unittest.TestCase):
    def test_repeated_tool_call_is_not_executed_twice_and_stops(self):
        responses = [
            _tool_message("find_nearby", {"category": "school", "radius": 1000}, "c1"),
            _tool_message("find_nearby", {"radius": 1000, "category": "school"}, "c2"),
            _text_message("Summary after stopping repeats."),
        ]
        seen_messages = []

        def fake_chat(messages, **kwargs):
            seen_messages.append((list(messages), kwargs.get("tools")))
            return responses.pop(0)

        with patch.object(agent, "_chat", side_effect=fake_chat), \
                patch.object(agent, "find_nearby", return_value=[_sample_place(0)]) as mock_nearby:
            res = agent.ask("Schools", 22.59, 88.26)

        self.assertEqual(mock_nearby.call_count, 1)
        self.assertEqual(len(res["steps"]), 1)
        self.assertEqual(res["answer"], "Summary after stopping repeats.")
        self.assertIsNone(seen_messages[-1][1])  # final summary call disables tools
        _assert_tool_protocol_complete(self, seen_messages[-1][0])

    def test_invalid_argument_twice_stops_loop(self):
        responses = [
            _tool_message("find_nearby", {"category": "school", "radius": "abc"}, "c1"),
            _tool_message("find_nearby", '{"category": "school", broken', "c2"),
            _text_message("Could not complete the request."),
        ]
        seen_messages = []

        def fake_chat(messages, **kwargs):
            seen_messages.append((list(messages), kwargs.get("tools")))
            return responses.pop(0)

        with patch.object(agent, "_chat", side_effect=fake_chat), \
                patch.object(agent, "find_nearby") as mock_nearby:
            res = agent.ask("Schools nearby", 22.59, 88.26)

        mock_nearby.assert_not_called()
        self.assertEqual(len(seen_messages), 3)
        self.assertIsNone(seen_messages[-1][1])
        self.assertEqual(res["answer"], "Could not complete the request.")
        self.assertEqual(res["places"], [])
        _assert_tool_protocol_complete(self, seen_messages[-1][0])

    def test_single_invalid_argument_allows_recovery(self):
        responses = [
            _tool_message("find_nearby", '{"category": "school", radius: 500}', "c1"),  # bad JSON
            _tool_message("find_nearby", {"category": "school", "radius": 500}, "c2"),
            _text_message("Found schools within 500 m."),
        ]
        with patch.object(agent, "_chat", side_effect=responses), \
                patch.object(agent, "find_nearby", return_value=[_sample_place(0)]) as mock_nearby:
            res = agent.ask("Schools within 500 m", 22.59, 88.26)

        self.assertEqual(mock_nearby.call_count, 1)
        self.assertEqual(res["answer"], "Found schools within 500 m.")
        self.assertEqual(len(res["places"]), 1)

    def test_unanswered_batch_calls_are_answered_when_budget_or_stop_hits(self):
        # Assistant message contains two tool calls; first is a repeat? Use 5 batch calls
        # to trigger MAX_TOOL_CALLS mid-batch, leaving later tool_calls unanswered.
        batch_calls = [
            {"id": f"c{i}", "type": "function",
             "function": {"name": "find_nearby", "arguments": json.dumps({"category": "school", "radius": 1000 + i * 100})}}
            for i in range(5)
        ]
        assistant_msg = {"role": "assistant", "content": None, "tool_calls": batch_calls}
        responses = [
            assistant_msg,
            _text_message("Stopped at budget."),
        ]
        seen_messages = []

        def fake_chat(messages, **kwargs):
            seen_messages.append(list(messages))
            return responses.pop(0)

        with patch.object(agent, "_chat", side_effect=fake_chat), \
                patch.object(agent, "find_nearby", return_value=[]):
            agent.ask("Schools", 22.59, 88.26)

        _assert_tool_protocol_complete(self, seen_messages[-1])


class UnsupportedCategoryTests(unittest.TestCase):
    def test_system_prompt_and_validation_name_supported_categories(self):
        for cat in agent.CATEGORY_LIST:
            self.assertIn(cat, agent.SYSTEM_PROMPT)
        self.assertIn("NEVER call a tool", agent.SYSTEM_PROMPT)

        validated, err = agent._validate_tool_call(
            "find_nearby", '{"category": "restaurant"}', 22.59, 88.26, None
        )
        self.assertIsNone(validated)
        for cat in agent.CATEGORY_LIST:
            self.assertIn(cat, err)
        self.assertIn("restaurant" if "restaurant" in err else "category", err)

    def test_fallback_lists_categories(self):
        text = agent._fallback_answer([], None, [])
        for cat in agent.CATEGORY_LIST:
            self.assertIn(cat, text)

    def test_tool_descriptions_match_rules(self):
        descs = {t["function"]["name"]: t["function"]["description"] for t in agent.TOOLS}
        self.assertIn("ONLY", descs["count_within"])
        self.assertIn("'how many'", descs["count_within"])
        self.assertIn("see, find", descs["find_nearby"])
        self.assertIn("nearest", descs["find_nearest"].lower())

    def test_pre_check_unsupported_request_calls_no_llm_or_tools(self):
        for q in ("Any restaurants around?", "Where can I find cafes nearby?", "Looking for pizza"):
            with patch.object(agent, "_chat") as mock_chat, \
                    patch.object(agent, "find_nearby") as mock_nearby:
                res = agent.ask(q, 22.59, 88.26)
            mock_chat.assert_not_called()
            mock_nearby.assert_not_called()
            self.assertEqual(res["steps"], [])
            self.assertEqual(res["places"], [])
            self.assertNotIn("tool_args", res)
            for cat in agent.CATEGORY_LIST:
                self.assertIn(cat, res["answer"])

    def test_mixed_supported_and_unsupported_question_not_prechecked(self):
        self.assertFalse(agent._is_pure_unsupported_request("Restaurants near the hospital"))
        self.assertFalse(agent._is_pure_unsupported_request("Where can I withdraw cash?"))

    def test_model_calling_tool_with_unsupported_category_executes_nothing(self):
        responses = [
            _tool_message("find_nearby", {"category": "restaurant", "radius": 500}, "c1"),
        ]
        with patch.object(agent, "_chat", side_effect=responses) as mock_chat, \
                patch.object(agent, "find_nearby") as mock_nearby:
            res = agent.ask("Show me places to eat dinner", 22.59, 88.26)
        mock_nearby.assert_not_called()
        self.assertEqual(mock_chat.call_count, 1)
        self.assertEqual(res["steps"], [])
        self.assertEqual(res["places"], [])
        for cat in agent.CATEGORY_LIST:
            self.assertIn(cat, res["answer"])

    def test_plural_supported_category_is_accepted(self):
        validated, err = agent._validate_tool_call(
            "find_nearby", '{"category": "Schools", "radius": 500}', 22.59, 88.26, None
        )
        self.assertIsNone(err)
        self.assertEqual(validated["category"], "school")


if __name__ == "__main__":
    unittest.main()
