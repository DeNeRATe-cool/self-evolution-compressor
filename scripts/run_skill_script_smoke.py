#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from context_compression.script_runner import SkillScriptError, run_skill_script


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test scripts inside a skill package.")
    parser.add_argument("skill_root", type=Path)
    args = parser.parse_args()
    script_dir = args.skill_root / "scripts"
    if not script_dir.exists():
        print(json.dumps({"status": "ok", "scripts": []}, indent=2))
        return 0
    results = []
    for script in sorted(script_dir.glob("*.py")):
        try:
            result = run_skill_script(script, {"items": [{"id": "a", "text": "answer evidence"}]})
        except SkillScriptError as exc:
            print(f"invalid: {script}: {exc}")
            return 1
        results.append({"script": script.name, "result_keys": sorted(result.keys())})
    print(json.dumps({"status": "ok", "scripts": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
