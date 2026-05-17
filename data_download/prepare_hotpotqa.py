#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
from pathlib import Path


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-")[:80]


def _from_hf(row: dict) -> dict:
    context = row.get("context") or {}
    titles = context.get("title") or []
    sentences = context.get("sentences") or []
    candidates = []
    for i, title in enumerate(titles):
        sent_list = sentences[i] if i < len(sentences) else []
        content = f"[{title}] " + " ".join(sent_list)
        candidates.append({"id": f"{title}_{i}", "type": "text", "content": content, "peek": content[:500]})
    return {
        "id": row.get("id"),
        "sample_id": row.get("id"),
        "query": row.get("question"),
        "answer": row.get("answer"),
        "candidates": candidates,
        "supporting_facts": row.get("supporting_facts"),
        "type": row.get("type"),
        "level": row.get("level"),
        "dataset": "hotpotqa",
    }


def _load_samples(source: str, hf_split: str) -> list[dict]:
    if source.startswith("hf"):
        from datasets import load_dataset

        dataset = load_dataset("hotpotqa/hotpot_qa", "distractor", split=hf_split)
        return [_from_hf(row) for row in dataset]

    source_path = Path(source)
    if source_path.is_file() and source_path.suffix == ".jsonl":
        return [json.loads(line) for line in source_path.read_text().splitlines() if line.strip()]
    samples = []
    for path in sorted(source_path.glob("*.json")):
        data = json.loads(path.read_text())
        data["_source_file"] = path.name
        samples.append(data)
    return samples


DEFAULT_SMOKE_SIZE = 5
DEFAULT_DEV_SIZE = 40


def _select(
    samples: list[dict],
    split: str,
    seed: int,
    smoke_size: int = DEFAULT_SMOKE_SIZE,
    dev_size: int = DEFAULT_DEV_SIZE,
) -> list[dict]:
    if smoke_size < 0 or dev_size < 0:
        raise ValueError("smoke_size and dev_size must be non-negative")
    rng = random.Random(seed)
    shuffled = list(samples)
    rng.shuffle(shuffled)
    if split == "full":
        return shuffled
    if split == "smoke":
        return shuffled[:smoke_size]
    if split == "dev":
        return shuffled[smoke_size : smoke_size + dev_size]
    raise ValueError(f"unknown split: {split}")


def _write_task(sample: dict, task_root: Path, index: int) -> None:
    sample_id = sample.get("sample_id") or sample.get("id") or f"sample-{index}"
    task_dir = task_root / f"hotpotqa-{index:04d}-{_safe_name(str(sample_id))}"
    files_dir = task_dir / "environment" / "files"
    tests_dir = task_dir / "tests"
    files_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)
    expected = sample.get("answer") or sample.get("final_answer") or sample.get("expected_answer") or ""

    candidates = sample.get("candidates") or sample.get("context") or []
    (files_dir / "sample.json").write_text(json.dumps(sample, ensure_ascii=False, indent=2))
    (files_dir / "candidates.json").write_text(
        json.dumps({"query": sample.get("query") or sample.get("question"), "candidates": candidates}, ensure_ascii=False, indent=2)
    )
    (files_dir / "expected.json").write_text(json.dumps({"answers": [expected] if expected else []}, ensure_ascii=False, indent=2))
    (task_dir / "instruction.md").write_text(
        "Answer the HotpotQA question using the provided candidates.\n\n"
        f"Question: {sample.get('query') or sample.get('question')}\n\n"
        "Candidate passages are available at /task/files/candidates.json.\n"
        "Write only the final short answer to /task/answer.txt.\n"
    )
    (task_dir / "task.toml").write_text(
        f'[metadata]\nname = "{task_dir.name}"\ndescription = "HotpotQA compression task"\n\n'
        "[timeouts]\ntask_timeout = 600\nverifier_timeout = 120\n"
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        "FROM compression-skill-base\n\nCOPY files/ /task/files/\n"
    )
    (tests_dir / "test.sh").write_text("#!/bin/bash\nset -e\npython3 /tests/test.py\n")
    (tests_dir / "test.py").write_text(
        r'''#!/usr/bin/env python3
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
'''
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Harbor HotpotQA tasks.")
    parser.add_argument(
        "--source",
        required=True,
        help="Path to local JSON/JSONL data, or 'hf' to load hotpotqa/hotpot_qa from Hugging Face cache/hub.",
    )
    parser.add_argument("--hf-split", default="validation")
    parser.add_argument("--output", type=Path, default=Path("tasks"))
    parser.add_argument("--split", choices=["smoke", "dev", "full"], default="smoke")
    parser.add_argument("--smoke-size", type=int, default=DEFAULT_SMOKE_SIZE)
    parser.add_argument("--dev-size", type=int, default=DEFAULT_DEV_SIZE)
    parser.add_argument("--seed", type=int, default=20260514)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    if args.smoke_size < 0 or args.dev_size < 0:
        parser.error("--smoke-size and --dev-size must be non-negative")
    if args.clean and args.output.exists():
        shutil.rmtree(args.output)
    args.output.mkdir(parents=True, exist_ok=True)
    selected = _select(_load_samples(args.source, args.hf_split), args.split, args.seed, args.smoke_size, args.dev_size)
    for index, sample in enumerate(selected):
        _write_task(sample, args.output, index)
    print(
        json.dumps(
            {
                "generated": len(selected),
                "output": str(args.output),
                "split": args.split,
                "smoke_size": args.smoke_size,
                "dev_size": args.dev_size,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
