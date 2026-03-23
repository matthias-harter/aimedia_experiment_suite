from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

from phase3_schema import CATEGORIES, HEADER, RequirementRow, ensure_parent


def read_review_rows(xlsx_path: Path) -> list[RequirementRow]:
    wb = load_workbook(xlsx_path)
    ws = wb['Review']
    actual = [ws.cell(row=1, column=i).value for i in range(1, len(HEADER) + 1)]
    if actual != HEADER:
        raise ValueError('Review-Sheet hat nicht die erwarteten Spalten.')
    rows: list[RequirementRow] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        values = list(row[:len(HEADER)])
        if not any(values):
            continue
        row_dict = dict(zip(HEADER, ["" if v is None else str(v).strip() for v in values]))
        rows.append(RequirementRow(**row_dict))
    return rows


def allocate_new_ids(rows: list[RequirementRow]) -> None:
    current_max = 0
    for row in rows:
        if row.req_id.startswith('NEW-'):
            try:
                current_max = max(current_max, int(row.req_id.split('-')[-1]))
            except Exception:
                pass
    for row in rows:
        if row.human_status == 'new' and not row.req_id:
            current_max += 1
            row.req_id = f'NEW-{current_max:03d}'


def included_rows(rows: list[RequirementRow]) -> list[RequirementRow]:
    kept = []
    for row in rows:
        if row.include_in_final.lower() != 'yes':
            continue
        if row.human_status.lower() == 'reject':
            continue
        if not row.final_text():
            continue
        kept.append(row)
    return kept


def write_validated_markdown(rows: list[RequirementRow], out_path: Path) -> None:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.category if row.category in CATEGORIES else 'Functional'].append(row)

    lines = [
        '# Validated Requirements\n\n',
        '## Review Metadata\n',
        f'- Total included requirements: **{len(rows)}**\n\n',
    ]
    for category in CATEGORIES:
        if not grouped[category]:
            continue
        lines.append(f'## {category}\n\n')
        for row in grouped[category]:
            lines.append(f'### {row.req_id}\n\n')
            lines.append(f'{row.final_text()}\n\n')
            if row.evidence_paths:
                lines.append(f'- Evidence: `{row.evidence_paths}`\n')
            if row.review_notes:
                lines.append(f'- Review notes: {row.review_notes}\n')
            lines.append('\n')
    ensure_parent(out_path).write_text(''.join(lines), encoding='utf-8')


def write_validation_log(rows: list[RequirementRow], csv_path: Path, json_path: Path) -> None:
    ensure_parent(csv_path)
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)
    ensure_parent(json_path).write_text(
        json.dumps([row.__dict__ for row in rows], indent=2, ensure_ascii=False),
        encoding='utf-8',
    )


def write_summary(rows: list[RequirementRow], out_path: Path) -> None:
    status_counter = Counter((r.human_status or '').lower() for r in rows)
    error_counter = Counter((r.error_type or '').lower() for r in rows if r.error_type)
    payload = {
        'total_rows': len(rows),
        'status_counts': dict(status_counter),
        'error_type_counts': dict(error_counter),
        'included_in_final': sum(1 for r in rows if r.include_in_final.lower() == 'yes' and r.human_status.lower() != 'reject'),
    }
    ensure_parent(out_path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('input_xlsx')
    ap.add_argument('-o', '--output-dir')
    args = ap.parse_args()
    input_xlsx = Path(args.input_xlsx).expanduser().resolve()
    out_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else input_xlsx.parent / 'phase3_output'
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = read_review_rows(input_xlsx)
    allocate_new_ids(rows)
    final_rows = included_rows(rows)
    write_validated_markdown(final_rows, out_dir / 'validated_requirements.md')
    write_validation_log(rows, out_dir / 'validation_log.csv', out_dir / 'validation_log.json')
    write_summary(rows, out_dir / 'validation_summary.json')
    print(f'Import abgeschlossen: {out_dir}')
    print(f'Final included requirements: {len(final_rows)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
