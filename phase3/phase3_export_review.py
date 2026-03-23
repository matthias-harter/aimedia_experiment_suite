
from __future__ import annotations
import argparse
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import FormulaRule
from phase3_schema import HEADER, HUMAN_STATUS, ERROR_TYPES, YES_NO, parse_markdown_table, ensure_parent

def add_dropdown(ws, col: str, values: list[str], start_row: int = 2, end_row: int = 5000) -> None:
    dv = DataValidation(type='list', formula1=f'"{",".join(values)}"', allow_blank=True); ws.add_data_validation(dv); dv.add(f"{col}{start_row}:{col}{end_row}")

def style_header(ws) -> None:
    fill = PatternFill('solid', fgColor='1F4E78'); font = Font(color='FFFFFF', bold=True)
    border = Border(left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'), top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9'))
    for cell in ws[1]: cell.fill=fill; cell.font=font; cell.alignment=Alignment(vertical='center', wrap_text=True); cell.border=border

def apply_conditional_formatting(ws, last_row: int) -> None:
    row_range=f"A2:L{max(last_row,2)}"; rules={'accept':'C6EFCE','edit':'FFF2CC','reject':'F4CCCC','new':'D9EAF7'}
    for status,color in rules.items(): ws.conditional_formatting.add(row_range, FormulaRule(formula=[f'$H2="{status}"'], stopIfTrue=False, fill=PatternFill('solid', fgColor=color)))

def set_layout(ws)->None:
    widths={'A':14,'B':24,'C':42,'D':28,'E':30,'F':14,'G':24,'H':14,'I':42,'J':18,'K':28,'L':14}
    for col,width in widths.items(): ws.column_dimensions[col].width=width
    ws.freeze_panes='A2'; ws.auto_filter.ref='A1:L1'
    for row in ws.iter_rows(min_row=2):
        for cell in row: cell.alignment=Alignment(vertical='top', wrap_text=True)

def build_workbook(rows):
    wb=Workbook(); ws=wb.active; ws.title='Review'; ws.append(HEADER)
    for row in rows: ws.append([row.req_id,row.category,row.requirement_text_raw,row.rationale,row.evidence_paths,row.llm_confidence,row.validation_notes_raw,'','','','','yes'])
    style_header(ws); set_layout(ws); add_dropdown(ws,'H',HUMAN_STATUS); add_dropdown(ws,'J',ERROR_TYPES); add_dropdown(ws,'L',YES_NO); apply_conditional_formatting(ws,ws.max_row)
    legend=wb.create_sheet('Legende'); legend['A1']='human_status'; legend['B1']='Bedeutung'; legend['A2']='accept'; legend['B2']='Requirement unverändert akzeptieren'; legend['A3']='edit'; legend['B3']='Requirement korrigieren'; legend['A4']='reject'; legend['B4']='Requirement verwerfen'; legend['A5']='new'; legend['B5']='Neue Requirement durch den Reviewer hinzufügen'; legend['D1']='error_type'
    for i,val in enumerate(ERROR_TYPES[1:],start=2): legend[f'D{i}']=val
    summary=wb.create_sheet('Summary'); summary['A1']='Metric'; summary['B1']='Value'; summary['A2']='Total rows'; summary['B2']='=COUNTA(Review!A:A)-1'; summary['A3']='accept'; summary['B3']='=COUNTIF(Review!H:H,"accept")'; summary['A4']='edit'; summary['B4']='=COUNTIF(Review!H:H,"edit")'; summary['A5']='reject'; summary['B5']='=COUNTIF(Review!H:H,"reject")'; summary['A6']='new'; summary['B6']='=COUNTIF(Review!H:H,"new")'; summary['A7']='included'; summary['B7']='=COUNTIF(Review!L:L,"yes")'
    for sheet in (legend,summary): style_header(sheet); [sheet.column_dimensions[c].__setattr__('width',28) for c in 'ABCD']
    return wb

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument('input_md'); ap.add_argument('-o','--output'); args=ap.parse_args()
    input_md=Path(args.input_md).expanduser().resolve(); output_xlsx=Path(args.output).expanduser().resolve() if args.output else input_md.with_name('requirements_review.xlsx')
    rows=parse_markdown_table(input_md.read_text(encoding='utf-8')); wb=build_workbook(rows); ensure_parent(output_xlsx); wb.save(output_xlsx); print(f'Export abgeschlossen: {output_xlsx}'); print(f'Requirements: {len(rows)}'); return 0
if __name__ == '__main__': raise SystemExit(main())
