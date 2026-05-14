#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from context_compression.skill_loader import SkillValidationError, load_skill_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a benchmark-specific skill package.")
    parser.add_argument("skill_root", type=Path)
    args = parser.parse_args()
    try:
        package = load_skill_package(args.skill_root)
    except SkillValidationError as exc:
        print(f"invalid: {exc}")
        return 1
    print(json.dumps({"status": "ok", "name": package.name, "files": [f.path for f in package.files]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
