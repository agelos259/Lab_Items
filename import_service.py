"""Excel preparation, atomic imports, immutable batches and safe undo."""
import hashlib
import io
import math
import json
import pandas as pd
from psycopg2.extras import Json
from config import CONDITIONS, EXCEL_COL_MAP
from db import get_connection
from queries import get_next_lab_id, get_or_create_category, get_or_create_location, get_or_create_subcategory

FIELDS = {
    'item_name':'Item Name', 'excel_category':'Category', 'excel_subcategory':'Subcategory', 'model':'Model',
    'manufacturer_sn':'S/N', 'quantity':'Qty', 'condition':'Condition',
    'received':'Received', 'location_name':'Location', 'project_name':'Project',
    'assigned_to':'Assigned To', 'expected_return_date':'Return Date',
    'unit_price_ex_vat':'Unit (ex VAT)', 'unit_price_inc_vat':'Unit (inc VAT)',
    'total_price_ex_vat':'Total (ex VAT)', 'total_price_inc_vat':'Total (inc VAT)',
}
PRICE_FIELDS = ['unit_price_ex_vat','unit_price_inc_vat','total_price_ex_vat','total_price_inc_vat']
ALIASES = {**EXCEL_COL_MAP, **{f:f for f in FIELDS}, **{v:k for k,v in FIELDS.items()},
    'MODEL':'model', 'ΜΟΝΤΕΛΟ ΣΥΣΚΕΥΗΣ':'model', 'ΟΝΟΜΑ':'item_name',
    'ΚΑΤΑΣΤΑΣΗ':'condition', 'PROJECT':'project_name', 'ΥΠΕΥΘΥΝΟΣ':'assigned_to',
    'ΗΜΕΡΟΜΗΝΙΑ ΕΠΙΣΤΡΟΦΗΣ':'expected_return_date'}


def _clean(value):
    return None if value is None or pd.isna(value) or str(value).strip().casefold() in ('','nan','none') else str(value).strip()


def _clean_price(value):
    value = _clean(value)
    return None if value in ('-', '—', '–') else value


def _parse_qty(value):
    try:
        return max(int(float(str(value).replace(',', '.').strip())), 1)
    except (ValueError, TypeError):
        return 1


def _to_float(value):
    try:
        n = float(str(value).replace(',', '.').strip())
        return n if math.isfinite(n) and n >= 0 else None
    except (ValueError, TypeError):
        return None


def _sheet_hash(file_bytes, sheet_name):
    return hashlib.sha256(file_bytes+b'::'+sheet_name.encode()).hexdigest()


def suggest_header_row(file_bytes,sheet_name):
    from inventory import normalize
    preview=pd.read_excel(io.BytesIO(file_bytes),sheet_name=sheet_name,header=None,nrows=10,dtype=str)
    item_headers={normalize(k) for k,v in ALIASES.items() if v=='item_name'}
    for i,record in preview.iterrows():
        if any(normalize(v).strip() in item_headers for v in record):
            return int(i)
    return 0


def _load_sheet(file_bytes, sheet_name, header_row):
    from inventory import normalize
    raw = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet_name, header=header_row, dtype=str)
    aliases = {normalize(k).strip():v for k,v in ALIASES.items()}
    columns = [aliases.get(normalize(str(c)).strip(), str(c).strip()) for c in raw.columns]
    if len(columns) != len(set(columns)):
        raise ValueError('Multiple Excel columns map to the same field. Rename/remove the duplicate columns.')
    raw.columns = columns
    if 'item_name' not in raw:
        return None, list(raw.columns)
    # Keep incomplete records so the user sees and can fix every missing name.
    raw=raw.dropna(how='all')
    # Sectioned inventory sheets repeat their header. Drop only clearly identified
    # header/title rows; retain incomplete item records for the user's review.
    repeated = raw['item_name'].map(lambda x: normalize(x).strip() in (normalize('ΜΟΝΤΕΛΟ'),'item name'))
    if 'excel_category' in raw:
        repeated &= raw['excel_category'].map(lambda x: normalize(x).strip() in (normalize('ΕΙΔΟΣ'),'category'))
    else:
        repeated &= False
    raw=raw.loc[~repeated].copy()
    if 'row_num' in raw:
        other=[c for c in raw if c!='row_num']
        title_only=raw[other].isna().all(axis=1) & raw['row_num'].map(lambda x: bool(_clean(x)) and not str(x).strip().isdigit())
        raw=raw.loc[~title_only]
    for field in PRICE_FIELDS:
        if field in raw:
            raw[field]=raw[field].map(_clean_price)
    return raw.reset_index(drop=True), None


def missing_fields(df):
    return [{'Field':label, 'Reason':'Missing column' if f not in df else 'Empty values',
             'Rows affected':len(df) if f not in df else int(df[f].map(_clean).isna().sum()), 'field':f}
            for f,label in FIELDS.items() if f not in df or df[f].map(_clean).isna().any()]


def apply_defaults(df, defaults):
    result = df.copy()
    for field, value in defaults.items():
        if field not in FIELDS or _clean(value) is None:
            continue
        if field not in result:
            result[field] = value
        else:
            result.loc[result[field].map(_clean).isna(), field] = value
    return result


def suggested_project_name(sheet):
    """Keep provenance without treating the duplicate PEP sheet as a new project."""
    prefix = 'Αντίγραφο του '
    return sheet[len(prefix):].strip() if sheet.startswith(prefix) else sheet.strip()


def preview_columns(df):
    """Place the two-level taxonomy and the selected project beside each item."""
    first = ['row_num', 'item_name', 'excel_category', 'excel_subcategory',
             'quantity', 'project_name', 'location_name', 'manufacturer_sn']
    ordered = [f for f in first if f in df] + [f for f in df if f not in first]
    return df[ordered].rename(columns={**FIELDS, 'row_num':'Row'})


def expanded_prices(row, quantity):
    """Each imported inventory record has quantity 1; keep row totals additive."""
    prices = [_to_float(row.get(field)) for field in PRICE_FIELDS]
    return [*prices[:2], *(p / quantity if p is not None else None for p in prices[2:])]


def expanded_serials(value, quantity):
    """Use individually listed serials only when the source has one per unit."""
    serial = _clean(value)
    if serial in ('-', '—', '–'):
        serial = None
    lines = [s.strip() for s in serial.splitlines() if s.strip()] if serial else []
    if len(lines) == quantity and len(set(lines)) == quantity:
        return lines
    return [serial] * quantity


def validate_sheet(df):
    errors = []
    for index,r in df.iterrows():
        prefix = f'Row {index+2}: '
        if not _clean(r.get('item_name')):
            errors.append(prefix+'Item Name is required.')
        if not _clean(r.get('location_name')):
            errors.append(prefix+'Location is required. Fill a common value or correct the Excel.')
        if _clean(r.get('excel_subcategory')) and not _clean(r.get('excel_category')):
            errors.append(prefix+'Subcategory requires a Category.')
        qty = _clean(r.get('quantity'))
        if qty:
            try:
                n = float(qty.replace(',', '.'))
                if not math.isfinite(n) or n < 1 or not n.is_integer():
                    raise ValueError()
            except ValueError:
                errors.append(prefix+'Qty must be a positive whole number.')
        cond = _clean(r.get('condition'))
        if cond and cond not in CONDITIONS:
            errors.append(prefix+'Condition must be one of: '+', '.join(CONDITIONS))
        for field in PRICE_FIELDS:
            if _clean(r.get(field)) and _to_float(r[field]) is None:
                errors.append(prefix+FIELDS[field]+' must be a nonnegative number.')
        expected = _clean(r.get('expected_return_date'))
        if expected:
            try:
                pd.Timestamp(expected).date().isoformat()
            except (ValueError, TypeError):
                errors.append(prefix+'Return Date is invalid.')
    return errors


def import_sheet(file_bytes, file_name, sheet, df, project_id, username, allow_repeat=False, create_project_name=None):
    from inventory import require_admin
    require_admin()
    errors = validate_sheet(df)
    if errors:
        raise ValueError('\n'.join(errors[:10]))
    conn = get_connection()
    inserted = 0
    try:
        conn.execute('LOCK TABLE items IN EXCLUSIVE MODE')
        h = _sheet_hash(file_bytes, sheet)
        if conn.execute('SELECT import_id FROM import_log WHERE file_hash=?', (h,)).fetchone() and not allow_repeat:
            raise ValueError('This sheet has already been imported.')
        if create_project_name:
            # Only the project explicitly selected in the preview may be created.
            # Serialize lookup plus insertion; legacy projects have no unique name constraint.
            conn.execute('LOCK TABLE projects IN SHARE ROW EXCLUSIVE MODE')
            matches = conn.execute('SELECT project_id FROM projects WHERE project_name=?', (create_project_name,)).fetchall()
            if len(matches) > 1:
                raise ValueError('Project name is ambiguous: '+create_project_name)
            if matches:
                project_id = matches[0]['project_id']
            else:
                project_id = conn.execute(
                    "INSERT INTO projects(project_name,status) VALUES (?,'Active') RETURNING project_id",
                    (create_project_name,)).fetchone()['project_id']
        log = conn.execute('''INSERT INTO import_log(file_hash,file_name,imported_by,row_count)
            VALUES (?,?,?,0) ON CONFLICT(file_hash) DO UPDATE SET imported_at=NOW(),
            imported_by=EXCLUDED.imported_by RETURNING import_id''',
            (h, f'{file_name} [{sheet}]', username)).fetchone()
        batch = conn.execute('''INSERT INTO import_batches(import_id,file_name,sheet_name,imported_by)
            VALUES (?,?,?,?) RETURNING batch_id''', (log['import_id'],file_name,sheet,username)).fetchone()['batch_id']
        for _,r in df.iterrows():
            cat = _clean(r.get('excel_category'))
            cid = get_or_create_category(conn,cat) if cat else None
            sub = _clean(r.get('excel_subcategory'))
            sid = get_or_create_subcategory(conn,cid,sub) if sub else None
            loc_id = get_or_create_location(conn,_clean(r.get('location_name')))
            pid = project_id
            project_name = _clean(r.get('project_name'))
            if project_name:
                projects = conn.execute('SELECT project_id FROM projects WHERE project_name=?', (project_name,)).fetchall()
                if len(projects) != 1:
                    raise ValueError('Project must match exactly one existing project: '+project_name)
                pid = projects[0]['project_id']
            uid = None
            user_name = _clean(r.get('assigned_to'))
            if user_name:
                users = conn.execute('SELECT user_id FROM users WHERE name=?', (user_name,)).fetchall()
                if len(users) != 1:
                    raise ValueError('Assigned To must match exactly one existing person: '+user_name)
                uid = users[0]['user_id']
            cond = _clean(r.get('condition')) or ('In Use' if uid else CONDITIONS[0])
            expected = _clean(r.get('expected_return_date'))
            expected = pd.Timestamp(expected).date().isoformat() if expected else None
            quantity = _parse_qty(r.get('quantity'))
            prices = expanded_prices(r, quantity)
            for serial in expanded_serials(r.get('manufacturer_sn'), quantity):
                iid = get_next_lab_id(conn)
                conn.execute('''INSERT INTO items(internal_id,item_name,category,category_id,subcategory_id,model,manufacturer_sn,
                    quantity,condition,received,unit_price_ex_vat,unit_price_inc_vat,total_price_ex_vat,total_price_inc_vat,
                    project_id,user_id,location_id,expected_return_date)
                    VALUES (?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?)''',
                    (iid,_clean(r.get('item_name')),cat,cid,sid,_clean(r.get('model')),serial,
                     cond,_clean(r.get('received')),*prices,pid,uid,loc_id,expected))
                conn.execute('''INSERT INTO import_batch_items(batch_id,internal_id,original_data)
                    SELECT ?,internal_id,to_jsonb(items)-'deleted_at' FROM items WHERE internal_id=?''', (batch,iid))
                inserted += 1
        conn.execute('UPDATE import_log SET row_count=? WHERE import_id=?', (inserted,log['import_id']))
        conn.execute('UPDATE import_batches SET row_count=? WHERE batch_id=?', (inserted,batch))
        conn.commit()
        return inserted, 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def batch_items(batch_id, conn=None, lock=False):
    owns = conn is None
    conn = conn or get_connection()
    try:
        rows = conn.execute('''SELECT i.*, b.original_data FROM import_batch_items b
            JOIN items i ON i.internal_id=b.internal_id WHERE b.batch_id=? ORDER BY i.internal_id'''
            + (' FOR UPDATE OF i' if lock else ''), (batch_id,)).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            original = data.pop('original_data')
            original.setdefault('subcategory_id',None)  # preserve pre-migration batch comparison semantics
            current = {k:v for k,v in data.items() if k != 'deleted_at'}
            result.append({**data,'changed':current != original,'charged':data['user_id'] is not None})
        return result
    finally:
        if owns:
            conn.close()


def batch_token(rows):
    # Includes values and deletion state to reject stale previews/concurrent edits.
    return hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()


def undo_batch(batch_id, selected_ids, preview_token):
    from inventory import require_admin
    require_admin()
    if not selected_ids:
        raise ValueError('Select items to move to trash.')
    conn = get_connection()
    try:
        rows = batch_items(batch_id,conn,lock=True)
        if batch_token(rows) != preview_token:
            raise ValueError('Items changed since the preview. Refresh and confirm again.')
        active = {r['internal_id']:r for r in rows if r['deleted_at'] is None}
        if not set(selected_ids) <= set(active):
            raise ValueError('Selection contains an item outside this import or already in trash.')
        for iid in selected_ids:
            conn.execute('UPDATE items SET deleted_at=NOW() WHERE internal_id=? AND deleted_at IS NULL', (iid,))
        conn.commit()
        return len(selected_ids)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
