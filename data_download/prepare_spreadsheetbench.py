#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import random
import shutil
import tarfile
from pathlib import Path


DEFAULT_SMOKE_SIZE = 5
DEFAULT_DEV_SIZE = 40
DEFAULT_CACHE_DIR = Path("data/external/spreadsheetbench")
HF_REPO_ID = "KAKA22/SpreadsheetBench"
HF_ARCHIVE_FILENAME = "spreadsheetbench_912_v0.1.tar.gz"
DEBIAN_APT_MIRROR = "https://mirrors.tuna.tsinghua.edu.cn/debian"
LIBREOFFICE_SETUP = (
    f"RUN sed -i 's#http://deb.debian.org/debian#{DEBIAN_APT_MIRROR}#g' /etc/apt/sources.list.d/debian.sources "
    "&& apt-get update "
    "&& apt-get install -y --no-install-recommends libreoffice-calc "
    "&& rm -rf /var/lib/apt/lists/*\n"
)


def _select(
    tasks: list,
    split: str,
    seed: int,
    smoke_size: int = DEFAULT_SMOKE_SIZE,
    dev_size: int = DEFAULT_DEV_SIZE,
) -> list:
    if smoke_size < 0 or dev_size < 0:
        raise ValueError("smoke_size and dev_size must be non-negative")
    rng = random.Random(seed)
    shuffled = list(tasks)
    rng.shuffle(shuffled)
    if split == "full":
        return shuffled
    if split == "smoke":
        return shuffled[:smoke_size]
    if split == "dev":
        return shuffled[smoke_size : smoke_size + dev_size]
    raise ValueError(f"unknown split: {split}")


def _safe_task_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-")[:80] or "task"


def _is_hf_source(source: str) -> bool:
    return source in {"hf", "huggingface"} or source.startswith("hf://")


def _download_hf_archive(cache_dir: Path) -> Path:
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("Install huggingface_hub or run through the project environment to use --source hf.") from exc

    path = hf_hub_download(
        repo_id=HF_REPO_ID,
        filename=HF_ARCHIVE_FILENAME,
        repo_type="dataset",
        cache_dir=str(cache_dir / "hf-cache"),
    )
    return Path(path)


def _safe_extract_tar(archive: Path, extract_root: Path) -> None:
    extract_root.mkdir(parents=True, exist_ok=True)
    root_resolved = extract_root.resolve()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            target = (extract_root / member.name).resolve()
            try:
                target.relative_to(root_resolved)
            except ValueError as exc:
                raise RuntimeError(f"unsafe archive member path: {member.name}") from exc
        tar.extractall(extract_root, filter="data")


def _extract_hf_archive(archive: Path, cache_dir: Path) -> Path:
    extract_root = cache_dir / "extracted"
    marker = extract_root / ".spreadsheetbench_extracted"
    if marker.exists():
        return extract_root
    if extract_root.exists():
        shutil.rmtree(extract_root)
    _safe_extract_tar(archive, extract_root)
    marker.write_text(str(archive))
    return extract_root


def _looks_like_metadata_row(value: object) -> bool:
    return isinstance(value, dict) and {"id", "instruction", "answer_position"}.issubset(value)


def _iter_json_rows(path: Path):
    if path.suffix == ".jsonl":
        for line in path.read_text().splitlines():
            if line.strip():
                value = json.loads(line)
                if _looks_like_metadata_row(value):
                    yield value
        return

    value = json.loads(path.read_text())
    if _looks_like_metadata_row(value):
        yield value
    elif isinstance(value, list):
        for item in value:
            if _looks_like_metadata_row(item):
                yield item
    elif isinstance(value, dict):
        for key in ("data", "examples", "samples", "tasks"):
            nested = value.get(key)
            if isinstance(nested, list):
                for item in nested:
                    if _looks_like_metadata_row(item):
                        yield item


def _load_metadata_rows(root: Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted([*root.rglob("*.jsonl"), *root.rglob("*.json")]):
        rows.extend(_iter_json_rows(path))
    if not rows:
        raise FileNotFoundError(f"no SpreadsheetBench metadata rows found under {root}")
    return rows


def _resolve_spreadsheet_dir(root: Path, row: dict) -> Path:
    dataset_id = str(row["id"])
    spreadsheet_path = str(row.get("spreadsheet_path") or "")
    candidates: list[Path] = []
    if spreadsheet_path:
        raw_path = Path(spreadsheet_path)
        candidates.extend([root / raw_path, root / "all_data_912" / raw_path])
        parts = raw_path.parts
        if "spreadsheet" in parts:
            tail = Path(*parts[parts.index("spreadsheet") :])
            candidates.extend([root / tail, root / "all_data_912" / tail])
    candidates.extend([root / "spreadsheet" / dataset_id, root / "all_data_912" / "spreadsheet" / dataset_id])

    for candidate in candidates:
        if candidate.is_dir():
            return candidate

    matches = [path for path in root.rglob(dataset_id) if path.is_dir() and path.parent.name == "spreadsheet"]
    if matches:
        return sorted(matches)[0]
    raise FileNotFoundError(f"spreadsheet files not found for SpreadsheetBench id {dataset_id}")


def _load_hf_task_specs(cache_dir: Path) -> list[dict]:
    archive = _download_hf_archive(cache_dir)
    root = _extract_hf_archive(archive, cache_dir)
    specs = []
    for row in _load_metadata_rows(root):
        specs.append({"row": row, "spreadsheet_dir": _resolve_spreadsheet_dir(root, row)})
    return specs


def _output_artifact_blocks(output_names: list[str]) -> str:
    return "".join(
        f'\n[[artifacts]]\nsource = "/task/files/{name}"\ndestination = "{name}"\n'
        for name in output_names
    )


def _append_output_artifacts(task_dir: Path, output_names: list[str]) -> None:
    if not output_names:
        return
    task_toml = task_dir / "task.toml"
    text = task_toml.read_text()
    missing = [name for name in output_names if f'/task/files/{name}' not in text]
    if missing:
        task_toml.write_text(text.rstrip() + "\n" + _output_artifact_blocks(missing))


def _output_names_from_instruction(path: Path) -> list[str]:
    if not path.exists():
        return []
    names = []
    for match in re.findall(r"/task/files/([^\s]+_output\.xlsx)", path.read_text()):
        if match not in names:
            names.append(match)
    return names


def _copy_local_task(path: Path, output: Path) -> None:
    dest = output / path.name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(path, dest)
    dockerfile = dest / "environment" / "Dockerfile"
    if dockerfile.exists():
        text = dockerfile.read_text().replace("FROM autoagent-base", "FROM compression-skill-base")
        text = text.replace(
            "RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-calc && rm -rf /var/lib/apt/lists/*\n",
            LIBREOFFICE_SETUP,
        )
        dockerfile.write_text(text)
    _append_output_artifacts(dest, _output_names_from_instruction(dest / "instruction.md"))


def _write_generated_task(spec: dict, output: Path) -> None:
    row = spec["row"]
    source_dir = spec["spreadsheet_dir"]
    dataset_id = str(row["id"])
    task_name = _safe_task_name(dataset_id)
    task_dir = output / task_name
    files_dir = task_dir / "environment" / "files"
    tests_dir = task_dir / "tests"
    if task_dir.exists():
        shutil.rmtree(task_dir)
    files_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    input_files = sorted(source_dir.glob("*_input.xlsx"))
    answer_files = sorted(source_dir.glob("*_answer.xlsx"))
    if not input_files or not answer_files:
        raise FileNotFoundError(f"missing input/answer xlsx files for SpreadsheetBench id {dataset_id}")
    for path in [*input_files, *answer_files]:
        shutil.copy2(path, files_dir / path.name)

    input_lines = "\n".join(f"- /task/files/{path.name}" for path in input_files)
    output_names = [f"{path.name.removesuffix('_input.xlsx')}_output.xlsx" for path in input_files]
    output_lines = "\n".join(f"- /task/files/{name}" for name in output_names)
    (task_dir / "instruction.md").write_text(
        f"{row['instruction']}\n\n"
        "You are given spreadsheet file(s) at:\n"
        f"{input_lines}\n\n"
        "Please manipulate the spreadsheet(s) according to the instruction above.\n"
        "You must save your output to:\n"
        f"{output_lines}\n\n"
        f"Instruction type: {row.get('instruction_type', '')}\n"
        f"Answer position: {row['answer_position']}\n"
    )
    (task_dir / "task.toml").write_text(
        f'[metadata]\nname = "{task_name}"\ndescription = "SpreadsheetBench task {dataset_id}"\n\n'
        "[timeouts]\ntask_timeout = 600\nverifier_timeout = 180\n"
        f"{_output_artifact_blocks(output_names)}"
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        "FROM compression-skill-base\n\n"
        f"{LIBREOFFICE_SETUP}\n"
        "COPY files/ /task/files/\n"
    )
    input_names = [path.name for path in input_files]
    (tests_dir / "test.sh").write_text("#!/bin/bash\nset -e\npython3 /tests/test.py\n")
    (tests_dir / "test.sh").chmod(0o755)
    (tests_dir / "test.py").write_text(
        f'''#!/usr/bin/env python3
import os
import json
import subprocess
import tempfile
import shutil
from pathlib import Path

import openpyxl
import datetime

INPUT_FILES = {json.dumps(input_names)}
ANSWER_POSITION = {json.dumps(str(row["answer_position"]))}

def datetime_to_float(dt):
    excel_start_date = datetime.datetime(1899, 12, 30)
    delta = dt - excel_start_date
    return delta.days + delta.seconds / 86400.0

def transform_value(v):
    if isinstance(v, (int, float)):
        v = round(float(v), 2)
    elif isinstance(v, datetime.time):
        v = str(v)[:-3]
    elif isinstance(v, datetime.datetime):
        v = round(datetime_to_float(v), 0)
    elif isinstance(v, str):
        try:
            v = round(float(v), 2)
        except ValueError:
            pass
    return v

def compare_cell_value(v1, v2):
    v1 = transform_value(v1)
    v2 = transform_value(v2)
    if (v1 == "" and v2 is None) or (v1 is None and v2 == ""):
        return True
    if (v1 == "" and v2 == "") or (v1 is None and v2 is None):
        return True
    if type(v1) != type(v2):
        return False
    return v1 == v2

def col_name2num(name):
    num = 0
    for c in name:
        num = num * 26 + (ord(c) - ord("A") + 1)
    return num

def parse_cell_range(range_str):
    start_cell, end_cell = range_str.split(":")
    start_col, start_row = "", ""
    for char in start_cell:
        if char.isdigit():
            start_row += char
        else:
            start_col += char
    end_col, end_row = "", ""
    for char in end_cell:
        if char.isdigit():
            end_row += char
        else:
            end_col += char
    return (col_name2num(start_col), int(start_row)), (col_name2num(end_col), int(end_row))

def generate_cell_names(range_str):
    if ":" not in range_str:
        return [range_str]
    (start_col, start_row), (end_col, end_row) = parse_cell_range(range_str)
    columns = [col_num2name(i) for i in range(start_col, end_col + 1)]
    return [f"{{col}}{{row}}" for col in columns for row in range(start_row, end_row + 1)]

def col_num2name(n):
    name = ""
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        name = chr(65 + remainder) + name
    return name

def recalc_with_libreoffice(filepath):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return False
    filepath = os.path.abspath(filepath)
    with tempfile.TemporaryDirectory() as tmpdir:
        result = subprocess.run(
            [soffice, "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", tmpdir, filepath],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            return False
        converted = os.path.join(tmpdir, os.path.basename(filepath))
        if os.path.isfile(converted):
            shutil.move(converted, filepath)
            return True
    return False

def cell_level_compare(wb_gt, wb_proc, sheet_name, cell_range):
    if sheet_name not in wb_proc:
        return False, "worksheet not found"
    ws_gt = wb_gt[sheet_name]
    ws_proc = wb_proc[sheet_name]
    cell_names = generate_cell_names(cell_range)
    for cell_name in cell_names:
        cell_gt = ws_gt[cell_name]
        cell_proc = ws_proc[cell_name]
        if not compare_cell_value(cell_gt.value, cell_proc.value):
            return False, f"Value difference at {{cell_gt.coordinate}}"
    return True, ""

def compare_workbooks(gt_file, proc_file, answer_position):
    if not os.path.exists(proc_file):
        return False, "File not exist"
    try:
        wb_gt = openpyxl.load_workbook(filename=gt_file, data_only=True)
        wb_proc = openpyxl.load_workbook(filename=proc_file, data_only=True)
    except Exception as e:
        return False, str(e)
    sheet_cell_ranges = answer_position.split(",")
    result_list = []
    for sheet_cell_range in sheet_cell_ranges:
        if "!" in sheet_cell_range:
            sheet_name, cell_range = sheet_cell_range.split("!")
            sheet_name = sheet_name.lstrip("'").rstrip("'")
        else:
            sheet_name = wb_gt.sheetnames[0]
            cell_range = sheet_cell_range
        sheet_name = sheet_name.lstrip("'").rstrip("'")
        cell_range = cell_range.lstrip("'").rstrip("'")
        result, msg = cell_level_compare(wb_gt, wb_proc, sheet_name, cell_range)
        result_list.append(result)
    return all(result_list), ""

def main():
    scores = []
    for input_name in INPUT_FILES:
        case_name = input_name[:-len("_input.xlsx")]
        output_path = f"/task/files/{{case_name}}_output.xlsx"
        answer_path = f"/task/files/{{case_name}}_answer.xlsx"
        if not os.path.exists(output_path):
            scores.append(0)
            continue
        recalc_with_libreoffice(output_path)
        recalc_with_libreoffice(answer_path)
        try:
            result, _ = compare_workbooks(answer_path, output_path, ANSWER_POSITION)
        except Exception:
            result = False
        scores.append(1 if result else 0)
    soft = sum(scores) / len(scores) if scores else 0.0
    hard = 1 if scores and all(scores) else 0
    Path("/logs/verifier").mkdir(parents=True, exist_ok=True)
    with open("/logs/verifier/reward.txt", "w") as f:
        f.write(str(soft))
    with open("/logs/verifier/score.json", "w") as f:
        json.dump({{"soft": soft, "hard": hard, "cases": scores}}, f)

if __name__ == "__main__":
    main()
'''
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare deterministic SpreadsheetBench Harbor tasks.")
    parser.add_argument(
        "--source",
        required=True,
        help="Path to a local Harbor task directory, or 'hf' to download KAKA22/SpreadsheetBench from Hugging Face.",
    )
    parser.add_argument("--output", type=Path, default=Path("tasks"))
    parser.add_argument("--split", choices=["smoke", "dev", "full"], default="smoke")
    parser.add_argument("--smoke-size", type=int, default=DEFAULT_SMOKE_SIZE)
    parser.add_argument("--dev-size", type=int, default=DEFAULT_DEV_SIZE)
    parser.add_argument("--seed", type=int, default=20260514)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    if args.smoke_size < 0 or args.dev_size < 0:
        parser.error("--smoke-size and --dev-size must be non-negative")

    if _is_hf_source(args.source):
        items = _load_hf_task_specs(args.cache_dir)
    else:
        source = Path(args.source)
        if not source.exists():
            parser.error(f"--source must be a local task directory or 'hf'; not found: {source}")
        items = sorted(path for path in source.iterdir() if path.is_dir() and (path / "task.toml").exists())
    selected = _select(items, args.split, args.seed, args.smoke_size, args.dev_size)
    if args.clean and args.output.exists():
        shutil.rmtree(args.output)
    args.output.mkdir(parents=True, exist_ok=True)
    for item in selected:
        if isinstance(item, Path):
            _copy_local_task(item, args.output)
        else:
            _write_generated_task(item, args.output)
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
