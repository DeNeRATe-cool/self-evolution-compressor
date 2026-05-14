#!/usr/bin/env python3
import json
import re
from pathlib import Path

def norm(text):
    text = text.lower().strip()
    text = re.sub(r"\b(a|an|the)\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())

expected = json.loads(Path("/task/files/expected.json").read_text()).get("answers", [])
answer_path = Path("/task/answer.txt")
score = 0.0
if answer_path.exists():
    got = norm(answer_path.read_text())
    if expected:
        score = 1.0 if any(got == norm(ans) for ans in expected) else 0.0
    else:
        score = 1.0 if bool(got) else 0.0
Path("/logs/verifier").mkdir(parents=True, exist_ok=True)
Path("/logs/verifier/reward.txt").write_text(str(score))
Path("/logs/verifier/score.json").write_text(json.dumps({"score": score, "has_expected": bool(expected)}))
