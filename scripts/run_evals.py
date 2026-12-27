"""Ask a fixed set of questions and score the model's choice. API must be running."""
import time

import httpx

# (question, expected category or None, expected radius in metres or None = any)
CASES = [
    ("I need medicine nearby", "pharmacy", None),
    ("What's the weather?", None, None),
    ("Which hospitals are within 8 km?", "hospital", 8000),
    ("Show schools within 2000 metres", "school", 2000),
    ("Where can I withdraw cash?", "bank", None),
    ("I want to report a theft", "police", None),
    ("Colleges within 3 km of me", "college", 3000),
    ("My child has a high fever, where do we go?", "hospital", None),
    ("Tell me a joke", None, None),
    ("Any restaurants around?", None, None),
]

passed = 0
for question, category, radius in CASES:
    start = time.time()
    res = httpx.get("http://localhost:8000/ask", params={"q": question}, timeout=200)
    args = res.json().get("tool_args", {}) if res.is_success else {}
    ok = (res.is_success and args.get("category") == category
          and (radius is None or args.get("radius") == radius))
    passed += ok
    print(f"{'PASS' if ok else 'FAIL'} {time.time() - start:5.1f}s  {question}  -> {args}")

print(f"\nAccuracy: {passed}/{len(CASES)} ({passed / len(CASES):.0%})")
