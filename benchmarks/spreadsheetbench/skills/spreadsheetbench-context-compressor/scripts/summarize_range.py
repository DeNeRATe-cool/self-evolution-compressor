#!/usr/bin/env python3
from __future__ import annotations

import json
import sys


def main() -> int:
    payload = json.load(sys.stdin)
    rows = payload.get("rows") or payload.get("items") or []
    max_rows = int(payload.get("max_rows", 6))
    summary = {
        "row_count": len(rows),
        "sample_rows": rows[:max_rows],
        "has_more_rows": len(rows) > max_rows,
    }
    if rows and isinstance(rows[0], dict):
        summary["columns"] = list(rows[0].keys())
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

