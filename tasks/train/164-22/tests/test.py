#!/usr/bin/env python3
import os
import json
import subprocess
import tempfile
import shutil
from pathlib import Path

import openpyxl
import datetime

DATASET_ID = "164-22"
ANSWER_POSITION = """'YEAR1!'A1:G1478,'YEAR2!'A1:G1480'"""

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
    return [f"{col}{row}" for col in columns for row in range(start_row, end_row + 1)]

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
            return False, f"Value difference at {cell_gt.coordinate}"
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
    for i in range(1, 4):
        output_path = f"/task/files/{i}_{DATASET_ID}_output.xlsx"
        answer_path = f"/task/files/{i}_{DATASET_ID}_answer.xlsx"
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
    soft = sum(scores) / len(scores)
    hard = 1 if all(scores) else 0
    with open("/logs/verifier/reward.txt", "w") as f:
        f.write(str(soft))
    with open("/logs/verifier/score.json", "w") as f:
        json.dump({"soft": soft, "hard": hard, "cases": scores}, f)

if __name__ == "__main__":
    main()
