"""Command-line entrypoint.

    python -m tds_extractor.cli --in ./datasheets --out polymer_data.xlsx
    python -m tds_extractor.cli --in ./datasheets --out master.xlsx --template master.xlsx

Drop datasheet PDFs in the --in folder, run, and the workbook is populated.
Re-running is safe: grades already present are skipped (dedupe).
"""
import argparse
import glob
import os
import sys

from . import router, excel_writer


def main(argv=None):
    ap = argparse.ArgumentParser(description="Populate a polymer datasheet workbook from a folder of PDFs.")
    ap.add_argument("--in", dest="indir", required=True, help="folder containing datasheet PDFs")
    ap.add_argument("--out", dest="out", required=True, help="output .xlsx path")
    ap.add_argument("--template", help="existing workbook to append into (preserves current data)")
    ap.add_argument("--no-llm", action="store_true", help="disable the LLM fallback (rules only)")
    ap.add_argument("--no-dedupe", action="store_true", help="write even if the grade already exists")
    args = ap.parse_args(argv)

    pdfs = sorted(glob.glob(os.path.join(args.indir, "*.pdf")))
    if not pdfs:
        print(f"No PDFs found in {args.indir}", file=sys.stderr)
        return 1

    records = []
    for p in pdfs:
        rec = router.extract_file(p, allow_llm=not args.no_llm)
        flag = "  REVIEW" if rec["needs_review"] else ""
        print(f"[{rec['backend']:4s}] {os.path.basename(p):32s} -> "
              f"{rec['manufacturer']}/{rec['grade']}/{rec['polymer']} "
              f"conf={rec['confidence']}{flag}")
        records.append(rec)

    written, skipped = excel_writer.write_records(
        records, args.out, template_path=args.template, dedupe=not args.no_dedupe)

    print(f"\nWrote {len(written)} grade(s) to {args.out}")
    for w in written:
        print("  +", w)
    for s in skipped:
        print("  =", s)
    n_review = sum(1 for r in records if r["needs_review"])
    if n_review:
        print(f"\n{n_review} grade(s) flagged for review (amber rows, NEEDS_REVIEW column).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
