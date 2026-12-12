"""Offline retrieval evaluation with individually inspectable failures."""
import json
from pathlib import Path
from ticketpilot.store import KB


def evaluate():
    path = Path(__file__).resolve().parent / "tests" / "retrieval.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    hits = known = rejected = unknown = 0
    for query, expected in cases:
        docs = KB.search(query)
        actual = docs[0]["id"] if docs else None
        if expected is not None:
            known += 1
            hits += int(expected == actual)
        else:
            unknown += 1
            rejected += int(actual is None)
        flag = "OK" if expected == actual else "MISS"
        print(f"{flag:4}  {query}  | expected={expected} top1={actual}")
    print(f"Top-1  {hits}/{known} ({hits/known:.1%})")
    print(f"Out-of-domain rejection  {rejected}/{unknown} ({rejected/unknown:.1%})")
    return hits == known and rejected == unknown


if __name__ == "__main__":
    raise SystemExit(0 if evaluate() else 1)
