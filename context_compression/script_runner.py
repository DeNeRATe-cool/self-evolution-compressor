from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


class SkillScriptError(RuntimeError):
    pass


def run_skill_script(script: str | Path, payload: dict[str, Any], timeout_sec: int = 10) -> dict[str, Any]:
    path = Path(script)
    if not path.exists():
        raise SkillScriptError(f"Missing script: {path}")
    result = subprocess.run(
        [sys.executable, str(path)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=timeout_sec,
        check=False,
    )
    if result.returncode != 0:
        raise SkillScriptError(result.stderr.strip() or f"Script failed: {path}")
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise SkillScriptError(f"Script did not return JSON: {path}") from exc
    if not isinstance(data, dict):
        raise SkillScriptError(f"Script must return a JSON object: {path}")
    return data

