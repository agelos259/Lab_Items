"""Generate a read-only inventory snapshot as an Excel download."""
from io import BytesIO
import math
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo


PRICE_COLUMNS = {'Unit (ex VAT)', 'Unit (inc VAT)', 'Total (ex VAT)', 'Total (inc VAT)'}


def _literal(cell, value):
    """Prevent any user-supplied text being interpreted as an Excel formula."""
    cell.value = str(value)
    cell.data_type = 's'


def build_inventory_excel(df: pd.DataFrame) -> bytes:
    """One row per inventory ID, all fields, regardless of UI grouping."""
    wb = Workbook()
    ws = wb.active
    ws.title = 'Inventory'
    columns = list(df.columns)
    for j, field in enumerate(columns, 1):
        cell = ws.cell(1, j)
        _literal(cell, field)
        cell.font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='17365D')
        cell.alignment = Alignment(vertical='center')
    for i, record in enumerate(df.itertuples(index=False, name=None), 2):
        for j, (field, value) in enumerate(zip(columns, record), 1):
            cell = ws.cell(i, j)
            if value is None or pd.isna(value):
                continue
            if field in PRICE_COLUMNS or field == 'Qty':
                try:
                    number = float(value)
                    if not math.isfinite(number):
                        continue
                    cell.value = int(number) if field == 'Qty' and number.is_integer() else number
                    cell.number_format = '#,##0' if field == 'Qty' else '#,##0.00##'
                except (TypeError, ValueError):
                    if value != '—':
                        _literal(cell, value)
            else:
                # Preserve ID/SN including leading zeroes, and literal text in names.
                _literal(cell, value)
            cell.alignment = Alignment(vertical='center')
    ws.freeze_panes = 'C2' if len(columns) >= 3 else 'A2'
    ws.row_dimensions[1].height = 25
    for j, field in enumerate(columns, 1):
        width = max(len(str(field))+3, 13)
        if not df.empty:
            width = max(width, min(55, max(len(str(v)) for v in df[field].dropna())+2)) if df[field].notna().any() else width
        ws.column_dimensions[get_column_letter(j)].width = width
    if columns and len(df):
        ref = f'A1:{get_column_letter(len(columns))}{len(df)+1}'
        table = Table(displayName='InventoryItems', ref=ref)
        table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True,
                                             showFirstColumn=False, showLastColumn=False, showColumnStripes=False)
        ws.add_table(table)
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def build_workbook(snapshot):
    """Full portable backup, excluding login credentials and deleted items."""
    from snapshot_import import ITEM_COLS, LOOKUPS, SUB_COLS, LOG_COLS
    wb=Workbook(); wb.remove(wb.active)
    headers={'Items':(*ITEM_COLS,'Subcategory'),**LOOKUPS,'Import Log':LOG_COLS,'Subcategories':SUB_COLS}
    for sheet, columns in headers.items():
        ws=wb.create_sheet(sheet)
        ws.append(list(columns))
        for cell in ws[1]:
            cell.font=Font(name='Calibri',bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='17365D')
        for r in snapshot.get(sheet,[]):
            if sheet=='Items' and r.get('_deleted'): continue
            ws.append([None]*len(columns))
            for i,c in enumerate(columns,1):
                value=r.get(c); cell=ws.cell(ws.max_row,i)
                if value is None: continue
                if c in PRICE_COLUMNS or c in ('Qty','ID','Items') and isinstance(value,(int,float)):
                    cell.value=value
                else:
                    _literal(cell,value.isoformat() if hasattr(value,'isoformat') else value)
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for i,col in enumerate(columns,1):
            ws.column_dimensions[get_column_letter(i)].width=max(14,min(44,max(len(col),*(len(str(ws.cell(j,i).value or '')) for j in range(1,ws.max_row+1)))+3))
    out=BytesIO(); wb.save(out); return out.getvalue()
