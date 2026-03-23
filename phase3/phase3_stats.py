from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

from phase3_schema import latex_escape, ensure_parent


def read_csv_rows(path: Path) -> list[dict]:
    with path.open('r', encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def write_validation_stats_tex(rows: list[dict], out_path: Path) -> None:
    total = len(rows)
    c = Counter((r.get('human_status') or '').strip().lower() for r in rows)
    tex = (
        "\\begin{table}[t]\n"
        "\\centering\n"
        "\\caption{Validation outcomes}\n"
        "\\begin{tabular}{lr}\n"
        "\\toprule\n"
        "Metric & Count \\\\n"
        "\\midrule\n"
        f"Total & {total} \\\\n"
        f"Accept & {c.get('accept', 0)} \\\\n"
        f"Edit & {c.get('edit', 0)} \\\\n"
        f"Reject & {c.get('reject', 0)} \\\\n"
        f"New & {c.get('new', 0)} \\\\n"
        "\\bottomrule\n"
        "\\end{tabular}\n"
        "\\end{table}\n"
    )
    ensure_parent(out_path).write_text(tex, encoding='utf-8')


def write_error_types_tex(rows: list[dict], out_path: Path) -> None:
    c = Counter((r.get('error_type') or '').strip() for r in rows if (r.get('error_type') or '').strip())
    body = "\n".join("{} & {} \\\\".format(latex_escape(k), v) for k, v in c.most_common())
    tex = (
        "\\begin{table}[t]\n"
        "\\centering\n"
        "\\caption{Error types observed during human validation}\n"
        "\\begin{tabular}{lr}\n"
        "\\toprule\n"
        "Error type & Count \\\\n"
        "\\midrule\n"
        f"{body}\n"
        "\\bottomrule\n"
        "\\end{tabular}\n"
        "\\end{table}\n"
    )
    ensure_parent(out_path).write_text(tex, encoding='utf-8')


def write_excerpt_tex(rows: list[dict], out_path: Path, n: int = 6) -> None:
    kept = [
        r for r in rows
        if (r.get('include_in_final') or '').lower() == 'yes'
        and (r.get('human_status') or '').lower() != 'reject'
    ][:n]
    body_lines = []
    for r in kept:
        req_id = latex_escape(r.get('req_id', ''))
        cat = latex_escape(r.get('category', ''))
        raw_text = r.get('requirement_text_raw', '') or ''
        final_text = (r.get('human_corrected_text') or r.get('requirement_text_raw') or '')
        raw = latex_escape((raw_text[:90] + '…') if len(raw_text) > 90 else raw_text)
        final = latex_escape((final_text[:90] + '…') if len(final_text) > 90 else final_text)
        body_lines.append("{} & {} & {} & {} \\\\".format(req_id, cat, raw, final))
    body = "\n".join(body_lines)
    tex = (
        "\\begin{table*}[t]\n"
        "\\centering\n"
        "\\caption{Illustrative excerpt from the validated RTM}\n"
        "\\begin{tabular}{p{1.6cm}p{2.6cm}p{5.2cm}p{5.2cm}}\n"
        "\\toprule\n"
        "ID & Category & Raw requirement & Final requirement \\\\n"
        "\\midrule\n"
        f"{body}\n"
        "\\bottomrule\n"
        "\\end{tabular}\n"
        "\\end{table*}\n"
    )
    ensure_parent(out_path).write_text(tex, encoding='utf-8')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('validation_log_csv')
    ap.add_argument('-o', '--output-dir', default='paper_tables')
    args = ap.parse_args()
    csv_path = Path(args.validation_log_csv).expanduser().resolve()
    out_dir = Path(args.output_dir).expanduser().resolve()
    rows = read_csv_rows(csv_path)
    write_validation_stats_tex(rows, out_dir / 'validation_stats.tex')
    write_error_types_tex(rows, out_dir / 'error_types.tex')
    write_excerpt_tex(rows, out_dir / 'rtm_excerpt.tex')
    print(f'LaTeX-Tabellen geschrieben nach: {out_dir}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
