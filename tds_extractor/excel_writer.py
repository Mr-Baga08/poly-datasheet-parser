"""Write normalized records into the workbook in the same long/tidy format as
the existing master: one grade = a block of property rows, with S.NO /
MANUFACTURER / GRADE filled only on the first row of the block.

Routes each grade to the sheet matching its polymer type. Adds audit columns
(confidence / review flag / source file / backend) so a human can verify the
uncertain ones. Dedupes by (manufacturer, grade) so re-running on the same
folder is safe and idempotent.
"""
import os
import shutil
import openpyxl
from openpyxl.styles import Font, PatternFill

DATA_HEADERS = ["S.NO", "MANUFACTURER", "GRADE", "PROPERTY", "TEST METHOD", "UNIT", "VALUE"]
AUDIT_HEADERS = ["CONFIDENCE", "NEEDS_REVIEW", "SOURCE_FILE", "BACKEND"]
AUDIT_START_COL = 9  # column I (col H left free for value-condition notes)

SHEET_FOR = {"LLDPE": "LLDPE", "LDPE": "LDPE", "HDPE": "HDPE", "mLLDPE": "mLLDPE"}

# Canonical emit order regardless of the order properties were parsed in.
EMIT_ORDER = ["mfi", "density", "ts_yield", "ts_break", "elongation", "dart",
              "tear", "haze", "gloss", "cof", "melt_temp", "slip", "heat_stab"]

_REVIEW_FILL = PatternFill("solid", fgColor="FFF3CD")  # amber for rows needing review


def _ensure_sheet(wb, name):
    if name in wb.sheetnames:
        ws = wb[name]
        if ws.max_row == 1 and ws.cell(1, 1).value is None:
            _write_headers(ws)
        return ws
    ws = wb.create_sheet(name)
    _write_headers(ws)
    return ws


def _write_headers(ws):
    for c, h in enumerate(DATA_HEADERS, start=1):
        ws.cell(1, c, h).font = Font(bold=True)
    for i, h in enumerate(AUDIT_HEADERS):
        ws.cell(1, AUDIT_START_COL + i, h).font = Font(bold=True)


def _existing_grades(ws):
    grades = set()
    for r in range(2, ws.max_row + 1):
        g = ws.cell(r, 3).value
        m = ws.cell(r, 2).value
        if g:
            grades.add((str(m).strip().upper() if m else "", str(g).strip().upper()))
    return grades


def _next_serial(ws):
    n = 0
    for r in range(2, ws.max_row + 1):
        v = ws.cell(r, 1).value
        if isinstance(v, (int, float)):
            n = max(n, int(v))
    return n + 1


def _ordered_props(rec):
    props = rec["properties"]
    keyed = [(k, props[k]) for k in EMIT_ORDER if k in props]
    extra = [(k, p) for k, p in props.items() if k not in EMIT_ORDER]  # e.g. llm_* keys
    return keyed + extra


def write_records(records, out_path, template_path=None, dedupe=True):
    if template_path and os.path.exists(template_path):
        if os.path.abspath(template_path) != os.path.abspath(out_path):
            shutil.copy(template_path, out_path)
        wb = openpyxl.load_workbook(out_path)
    else:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)

    written, skipped = [], []
    for rec in records:
        sheet_name = SHEET_FOR.get(rec.get("polymer") or "", "UNSORTED")
        ws = _ensure_sheet(wb, sheet_name)
        key = ((rec["manufacturer"] or "").upper(), (rec["grade"] or "").upper())

        if dedupe and key in _existing_grades(ws):
            skipped.append(f"{rec['grade']} ({rec['manufacturer']}) already in {sheet_name}")
            continue

        serial = _next_serial(ws)
        row = ws.max_row + 1
        first = True
        for _, p in _ordered_props(rec):
            ws.cell(row, 1, serial if first else None)
            ws.cell(row, 2, rec["manufacturer"] if first else None)
            ws.cell(row, 3, rec["grade"] if first else None)
            ws.cell(row, 4, p["label"])
            ws.cell(row, 5, p["method"])
            ws.cell(row, 6, p["unit"])
            ws.cell(row, 7, p["value"])
            if first:
                ws.cell(row, AUDIT_START_COL, rec["confidence"])
                ws.cell(row, AUDIT_START_COL + 1, "YES" if rec["needs_review"] else "")
                ws.cell(row, AUDIT_START_COL + 2, rec["source_file"])
                ws.cell(row, AUDIT_START_COL + 3, rec.get("backend"))
            if rec["needs_review"]:
                for c in range(1, 8):
                    ws.cell(row, c).fill = _REVIEW_FILL
            row += 1
            first = False
        written.append(f"{rec['grade']} ({rec['manufacturer']}) -> {sheet_name} [{len(_ordered_props(rec))} props]")

    for ws in wb.worksheets:
        _autosize(ws)
    wb.save(out_path)
    return written, skipped


def _autosize(ws):
    widths = {1: 6, 2: 13, 3: 12, 4: 42, 5: 13, 6: 10, 7: 14, 9: 11, 10: 13, 11: 26, 12: 9}
    for col, w in widths.items():
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = w
