#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys


def words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", text)}


def main() -> int:
    payload = json.load(sys.stdin)
    query_terms = words(payload.get("query", ""))
    items = payload.get("items", [])
    ranked = []
    for item in items:
        text = item.get("text") or item.get("content") or ""
        item_terms = words(text)
        score = len(query_terms & item_terms)
        if any(marker in text.lower() for marker in ["answer", "evidence", "supporting", "verifier"]):
            score += 2
        ranked.append({"id": item.get("id"), "score": score, "text": text[:500]})
    ranked.sort(key=lambda row: row["score"], reverse=True)
    selected = [row["id"] for row in ranked if row["score"] > 0][:8]
    print(json.dumps({"selected_ids": selected, "ranked": ranked[:12]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

