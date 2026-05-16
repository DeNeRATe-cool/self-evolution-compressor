#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from context_compression.skill_loader import SkillValidationError, load_skill_package


GENERATED_COMPRESSOR_KEYS = {
    "compressed_input_items",
    "kept_item_ids",
    "dropped_item_ids",
    "summary_items",
    "rationale",
    "risk_level",
}


def _validate_generator_skill(skill_root: Path) -> None:
    package = load_skill_package(skill_root)
    if not package.description.startswith("Load when generating"):
        raise SkillValidationError("Generator skill description must start with 'Load when generating'")
    scripts_dir = skill_root / "scripts"
    if scripts_dir.exists():
        raise SkillValidationError("Generator skill packages must not contain scripts/")
    schema_path = skill_root / "assets" / "output_schema.json"
    if not schema_path.exists():
        raise SkillValidationError("Generator skill packages must include assets/output_schema.json")
    try:
        schema = json.loads(schema_path.read_text())
    except json.JSONDecodeError as exc:
        raise SkillValidationError(f"Generator output schema is invalid JSON: {exc}") from exc
    required = set(schema.get("required") or [])
    missing = GENERATED_COMPRESSOR_KEYS - required
    if missing:
        raise SkillValidationError(f"Generator output schema missing required keys: {sorted(missing)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a benchmark-specific skill package.")
    parser.add_argument("--kind", choices=["runtime", "generator"], default="runtime")
    parser.add_argument("skill_root", type=Path)
    args = parser.parse_args()
    try:
        if args.kind == "generator":
            _validate_generator_skill(args.skill_root)
        package = load_skill_package(args.skill_root)
    except SkillValidationError as exc:
        print(f"invalid: {exc}")
        return 1
    print(
        json.dumps(
            {"status": "ok", "kind": args.kind, "name": package.name, "files": [f.path for f in package.files]},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
