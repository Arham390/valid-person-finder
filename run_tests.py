"""
run_tests.py
------------
Reads Test data.xlsx, calls the /find-person API for every row,
saves results to test_results.xlsx (written after EVERY row so
partial results are never lost on interruption).

Usage (server must be running):
    python run_tests.py
"""

import sys
import time
import requests
import openpyxl
from openpyxl.styles import PatternFill, Font
from pathlib import Path

# Force UTF-8 output on Windows so Unicode chars don't crash
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API_URL  = "http://127.0.0.1:8000/find-person"
XL_IN    = Path("Test data.xlsx")
XL_OUT   = Path("test_results.xlsx")

# ── Color fills ──────────────────────────────────────────────────────────────
GREEN  = PatternFill("solid", fgColor="C6EFCE")
YELLOW = PatternFill("solid", fgColor="FFEB9C")
RED    = PatternFill("solid", fgColor="FFC7CE")
GREY   = PatternFill("solid", fgColor="D9D9D9")
BLUE   = PatternFill("solid", fgColor="2F5496")

COL_WIDTHS = [28, 38, 16, 16, 28, 12, 18, 45, 12, 50]


def conf_fill(conf: float) -> PatternFill:
    if conf >= 0.70: return GREEN
    if conf >= 0.35: return YELLOW
    return RED


def save_wb(wb: openpyxl.Workbook):
    wb.save(XL_OUT)


def run():
    wb_in = openpyxl.load_workbook(XL_IN)
    ws_in = wb_in.active
    rows  = list(ws_in.iter_rows(min_row=2, values_only=True))
    total = len([r for r in rows if r[0] or r[1]])

    # ── Build output workbook ─────────────────────────────────────────────
    wb_out = openpyxl.Workbook()
    ws     = wb_out.active
    ws.title = "Results"

    headers = [
        "Company", "Designation",
        "First Name", "Last Name", "Full Name",
        "Confidence", "Source Type", "Source URL",
        "Status", "Agent Log (last 3 steps)",
    ]
    ws.append(headers)
    for col_idx, cell in enumerate(ws[1], 1):
        cell.fill = BLUE
        cell.font = Font(bold=True, color="FFFFFF")
        ws.column_dimensions[cell.column_letter].width = COL_WIDTHS[col_idx - 1]
    ws.freeze_panes = "A2"
    save_wb(wb_out)   # write header immediately

    found = failed = skipped = 0

    for i, row in enumerate(rows, 1):
        title   = str(row[0] or "").strip()
        company = str(row[1] or "").strip()

        if not company or not title:
            skipped += 1
            continue

        print(f"\n[{i}/{len(rows)}] {company!r}  |  {title!r}")

        try:
            resp = requests.post(
                API_URL,
                json    = {"company": company, "designation": title, "fetch_pages": False},
                timeout = 60,
            )
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            print(f"  [X]  API error: {exc}")
            out = [company, title, "", "", "", "—", "", "", "API ERROR", str(exc)]
            ws.append(out)
            for col_idx in range(1, len(out) + 1):
                ws.cell(ws.max_row, col_idx).fill = GREY
            failed += 1
            save_wb(wb_out)
            time.sleep(1)
            continue

        if payload.get("success") and payload.get("data"):
            d     = payload["data"]
            conf  = d.get("confidence", 0)
            notes = " → ".join((d.get("agent_log") or [])[-3:])
            print(f"  [OK] {d['full_name']}  (conf={conf:.0%}  src={d['source_type']})")

            out = [
                company, title,
                d["first_name"], d["last_name"], d["full_name"],
                f"{conf:.0%}", d["source_type"], d["source_url"],
                "FOUND", notes,
            ]
            ws.append(out)
            fill = conf_fill(conf)
            for col_idx in range(1, len(out) + 1):
                ws.cell(ws.max_row, col_idx).fill = fill
            found += 1
        else:
            err   = payload.get("error", {}) or {}
            msg   = err.get("message", "No result")
            notes = " → ".join((err.get("agent_log") or [])[-2:])
            print(f"  [X]  Not found -- {msg}")

            out = [company, title, "", "", "", "—", "", "", "NOT FOUND", notes]
            ws.append(out)
            for col_idx in range(1, len(out) + 1):
                ws.cell(ws.max_row, col_idx).fill = RED
            failed += 1

        save_wb(wb_out)   # ← persist after every row
        time.sleep(1.5)

    # ── Summary ───────────────────────────────────────────────────────────
    ws.append([])
    rate = f"{found}/{total}" if total else "0/0"
    pct  = f"{found/total:.0%}" if total else "N/A"
    ws.append(["SUMMARY", "", "", "", "", f"{rate} found ({pct})", "", "",
               f"Found={found}  Not found={failed}  Skipped={skipped}", ""])
    for col_idx in range(1, 10):
        ws.cell(ws.max_row, col_idx).font = Font(bold=True)
    save_wb(wb_out)

    print(f"\n{'='*60}")
    print(f"Done!  {rate} found  ({pct})")
    print(f"Results saved → {XL_OUT.resolve()}")


if __name__ == "__main__":
    run()
