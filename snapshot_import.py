"""Round-trip Excel snapshots. Preview is pure; writes are atomic and ID-based."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import math
import re

from openpyxl import load_workbook
from config import CONDITIONS, PROJECT_STATUSES

ITEM_COLS = ('ID','Item Name','Model','Category','S/N','Qty','Condition','Received',
             'Assigned To','Project','Location','Unit (ex VAT)','Unit (inc VAT)',
             'Total (ex VAT)','Total (inc VAT)','Return Date')
LOOKUPS = {'Projects':('ID','Project','Grant Code','Status'), 'Locations':('ID','Location'),
           'Categories':('ID','Category'), 'Users':('ID','Name','Role','Email')}
SUB_COLS = ('Category','Subcategory')
LOG_COLS = ('File','Imported At','Imported By','Items')
FIELD_MAP = dict(zip(ITEM_COLS[1:], ('item_name','model','category','manufacturer_sn','quantity',
    'condition','received','user_id','project_id','location_id','unit_price_ex_vat',
    'unit_price_inc_vat','total_price_ex_vat','total_price_inc_vat','expected_return_date')))
PRICE_COLS = ITEM_COLS[11:15]


def clean(value):
    if value is None: return None
    if isinstance(value, datetime): return value.date().isoformat()
    text = str(value).strip()
    return None if text in ('','—','–','-') else text


def key(value):
    return clean(value).casefold() if clean(value) else None


def parse_workbook(data):
    wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        full = 'Items' in wb.sheetnames or any(s in wb.sheetnames for s in LOOKUPS)
        expected = {'Items':ITEM_COLS, **LOOKUPS, 'Import Log':LOG_COLS} if full else {'Inventory':ITEM_COLS}
        if 'Subcategories' in wb.sheetnames: expected['Subcategories']=SUB_COLS
        result, errors = {}, []
        for sheet, required in expected.items():
            if sheet not in wb.sheetnames:
                errors.append(f'Missing sheet: {sheet}'); continue
            if sheet == 'Import Log': continue  # historical log is never replayed
            rows=iter(wb[sheet].values)
            headers=tuple(clean(x) for x in next(rows,()))
            missing=[c for c in required if c not in headers]
            if missing: errors.append(f'{sheet}: missing columns: {", ".join(missing)}')
            if len([h for h in headers if h]) != len(set(h for h in headers if h)):
                errors.append(f'{sheet}: duplicate column headers')
            result[sheet]=[dict(zip(headers,row), _row=i) for i,row in enumerate(rows,2)
                           if any(clean(x) is not None for x in row)]
            if sheet in ('Items','Inventory'): result['has_subcategory']='Subcategory' in headers
        if errors: raise ValueError('\n'.join(errors))
        result['Items']=result.pop('Inventory',result.get('Items',[]))
        result['full']=full
        return result
    finally: wb.close()


def DB_snapshot(conn):
    """Use actual values, not presentation placeholders, for comparisons."""
    queries = {
        'Items': '''SELECT i.internal_id AS "ID",i.item_name AS "Item Name",i.model AS "Model",
          COALESCE(c.category_name,i.category) AS "Category",s.subcategory_name AS "Subcategory",
          i.manufacturer_sn AS "S/N",i.quantity AS "Qty",i.condition AS "Condition",i.received AS "Received",
          u.name AS "Assigned To",p.project_name AS "Project",l.location_name AS "Location",
          i.unit_price_ex_vat AS "Unit (ex VAT)",i.unit_price_inc_vat AS "Unit (inc VAT)",
          i.total_price_ex_vat AS "Total (ex VAT)",i.total_price_inc_vat AS "Total (inc VAT)",
          i.expected_return_date AS "Return Date",i.deleted_at AS _deleted,i.user_id AS _user_id,
          i.project_id AS _project_id,i.category_id AS _category_id,i.location_id AS _location_id,
          i.subcategory_id AS _subcategory_id,i.change_version AS _version
          FROM items i LEFT JOIN categories c ON i.category_id=c.category_id
          LEFT JOIN subcategories s ON i.subcategory_id=s.subcategory_id
          LEFT JOIN users u ON i.user_id=u.user_id LEFT JOIN projects p ON i.project_id=p.project_id
          LEFT JOIN locations l ON i.location_id=l.location_id ORDER BY i.internal_id''',
        'Projects':'SELECT project_id AS "ID",project_name AS "Project",grant_code AS "Grant Code",status AS "Status" FROM projects ORDER BY project_id',
        'Locations':'SELECT location_id AS "ID",location_name AS "Location" FROM locations ORDER BY location_id',
        'Categories':'SELECT category_id AS "ID",category_name AS "Category" FROM categories ORDER BY category_id',
        'Users':'SELECT user_id AS "ID",name AS "Name",role AS "Role",email AS "Email" FROM users ORDER BY user_id',
        'Subcategories':'''SELECT s.subcategory_id AS "ID",c.category_name AS "Category",s.subcategory_name AS "Subcategory"
            FROM subcategories s JOIN categories c ON c.category_id=s.category_id ORDER BY s.subcategory_id''',
    }
    return {s:[dict(r) for r in conn.execute(q).fetchall()] for s,q in queries.items()}


def number(value, integer=False):
    if clean(value) is None: return None
    if isinstance(value,bool): raise ValueError('not numeric')
    n=float(value)
    if not math.isfinite(n) or n<0 or (integer and (not n.is_integer() or n<1 or n>2147483647)):
        raise ValueError('invalid number')
    return int(n) if integer else n


def preview(file, db):
    """No database calls. Return valid rows, lookup changes and all problems."""
    problems, changes, actions = [], [], []
    indexes={}
    specs={'Locations':('Location',),'Categories':('Category',),'Projects':('Project',),
           'Users':('Email',),'Subcategories':SUB_COLS}
    def natural(sheet,row):
        # Locations are intentionally exact: preserve the original names.
        return tuple(clean(row.get(c)) if sheet=='Locations' else key(row.get(c)) for c in specs[sheet])
    def problem(sheet,row,msg, fatal=False):
        problems.append({'Sheet':sheet,'Row':row.get('_row'), 'ID':row.get('ID'),
                         'Item Name':row.get('Item Name'), 'Problem':msg,'Fatal':fatal})
    for sheet in specs:
        index={}
        for row in db.get(sheet,[]): index.setdefault(natural(sheet,row),[]).append(dict(row))
        indexes[sheet]=index
    def add_lookup(sheet,row,explicit=True):
        nk=natural(sheet,row)
        if not all(nk): raise ValueError('Missing '+', '.join(specs[sheet]))
        existing=indexes[sheet].get(nk,[])
        if len(existing)>1: raise ValueError('Ambiguous database '+sheet+' name/key')
        fields={'Projects':('Grant Code','Status'),'Users':('Name','Role')}.get(sheet,())
        new={c:clean(row.get(c)) for c in specs[sheet]+fields}
        if sheet=='Users' and (not new['Name'] or not new['Role']): raise ValueError('Name and Role required')
        if sheet=='Projects' and new['Status'] not in PROJECT_STATUSES: raise ValueError('Invalid Project Status')
        if existing:
            old=existing[0]; new.update({c:old[c] for c in specs[sheet]}); new['ID']=old.get('ID')
            if explicit and any(clean(old.get(c))!=new[c] for c in fields):
                changes.append((sheet,'update',new)); indexes[sheet][nk]=[new]
            return indexes[sheet][nk][0]
        new['ID']=None
        changes.append((sheet,'new',new)); indexes[sheet][nk]=[new]
        return new
    for sheet in specs:
        seen=set()
        for row in file.get(sheet,[]):
            try:
                nk=natural(sheet,row)
                if nk in seen: raise ValueError('Duplicate lookup key in file')
                seen.add(nk)
                if sheet=='Subcategories' and (key(row.get('Category')),) not in indexes['Categories']:
                    raise ValueError('Unknown parent Category')
                add_lookup(sheet,row)
            except ValueError as e: problem(sheet,row,str(e),True)
    existing={r['ID']:r for r in db.get('Items',[])}
    ids=Counter(clean(r.get('ID')) for r in file['Items'])
    def resolve(sheet,name):
        if name is None: return None
        if sheet=='Users':
            matches=[r for group in indexes[sheet].values() for r in group if key(r['Name'])==key(name)]
        else:
            matches=indexes[sheet].get((name if sheet=='Locations' else key(name),),[])
        if len(matches)!=1: raise ValueError(f'{sheet}: {name} is '+('ambiguous' if matches else 'not found'))
        if sheet=='Users' and len(indexes['Users'].get((key(matches[0]['Email']),),[]))!=1:
            raise ValueError(f'Users: email for {name} is ambiguous')
        return matches[0]
    for row in file['Items']:
        try:
            iid=clean(row.get('ID'))
            if not iid or not re.fullmatch(r'LAB-\d{1,10}',iid) or int(iid[4:])>2147483647: raise ValueError('Invalid or missing LAB ID')
            if ids[iid]>1: raise ValueError('Duplicate item ID in file')
            old=existing.get(iid)
            if old and old.get('_deleted'): raise ValueError('ID belongs to an item in trash; restore it first')
            r={c:clean(row.get(c)) for c in ITEM_COLS}; r['ID']=iid
            if not r['Item Name']: raise ValueError('Missing Item Name')
            if not r['Location']: raise ValueError('Missing Location')
            if r['Condition'] not in CONDITIONS: raise ValueError('Invalid Condition')
            r['Qty']=number(row['Qty'],True)
            if r['Qty'] is None: raise ValueError('Missing Qty')
            for col in PRICE_COLS:
                try: r[col]=number(row[col])
                except (TypeError,ValueError,OverflowError): raise ValueError('Invalid '+col)
            if file['has_subcategory']: sub=clean(row.get('Subcategory'))
            else: sub=clean(old.get('Subcategory')) if old and key(old.get('Category'))==key(r['Category']) else None
            if sub and not r['Category']: raise ValueError('Subcategory requires Category')
            # Validate all references before creating implicit lookups for a single-sheet file.
            user=resolve('Users',r['Assigned To']); project=resolve('Projects',r['Project'])
            r['Assigned To']=user['Name'] if user else None; r['Project']=project['Project'] if project else None
            for sh,col in [('Locations','Location'),('Categories','Category')]:
                if r[col] is None: continue
                if not file['full'] and natural(sh,{col:r[col]}) not in indexes[sh]: add_lookup(sh,{col:r[col]},False)
                r[col]=resolve(sh,r[col])[col]
            if sub:
                sk=natural('Subcategories',{'Category':r['Category'],'Subcategory':sub})
                if sk not in indexes['Subcategories']: add_lookup('Subcategories',{'Category':r['Category'],'Subcategory':sub},False)
                matches=indexes['Subcategories'][sk]
                if len(matches)!=1: raise ValueError('Ambiguous Subcategory')
                sub=matches[0]['Subcategory']
            r['Subcategory']=sub
            def equal(c):
                if c in PRICE_COLS:
                    a,b=r[c],old.get(c)
                    return a==b or (a is not None and b is not None and math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-8))
                return (r[c] if c=='Qty' else clean(r[c]))==(old.get(c) if c=='Qty' else clean(old.get(c)))
            different=[c for c in (*ITEM_COLS[1:],'Subcategory') if old and not equal(c)]
            # An updated user name can hide a change of identity in the display text.
            for col,ref in [('Assigned To',user),('Project',project)]:
                db_id=old.get('_user_id' if col=='Assigned To' else '_project_id') if old else None
                if old and (ref.get('ID') if ref else None)!=db_id and col not in different: different.append(col)
            actions.append({'action':'new' if old is None else 'update' if different else 'unchanged',
                            'row':r,'fields':different, 'user_email':user['Email'] if user else None,
                            'version':old.get('_version') if old else None})
        except (ValueError,TypeError,OverflowError) as e: problem('Items',row,str(e))
    return {'actions':actions,'lookups':changes,'problems':problems}


def apply_import(data, filename, username, expected, repeat=False):
    from db import get_connection
    from queries import get_or_create_category,get_or_create_location,get_or_create_subcategory
    conn=get_connection()
    try:
        # Prevent concurrent writes between the fresh comparison and UPDATE/INSERT.
        conn.execute('LOCK TABLE categories,locations,projects,users,subcategories,items,import_log IN SHARE ROW EXCLUSIVE MODE')
        h=sha256(data).hexdigest()
        if conn.execute('SELECT import_id FROM import_log WHERE file_hash=?',(h,)).fetchone() and not repeat:
            raise ValueError('File already imported. Confirm Import anyway.')
        db=DB_snapshot(conn); fresh=preview(parse_workbook(data),db)
        if fresh!=expected: raise ValueError('Database changed since preview. Preview the file again.')
        if any(p['Fatal'] for p in fresh['problems']): raise ValueError('Correct lookup problems first.')
        refs={}
        for s,col in [('Locations','Location'),('Categories','Category'),('Projects','Project'),('Users','Email')]:
            refs[s]={(r[col] if s=='Locations' else key(r[col])):r['ID'] for r in db[s]}
        subrefs={(key(r['Category']),key(r['Subcategory'])):r['ID'] for r in db['Subcategories']}
        for sheet,action,r in fresh['lookups']:
            if sheet=='Locations': refs[sheet][r['Location']]=get_or_create_location(conn,r['Location'])
            elif sheet=='Categories': refs[sheet][key(r['Category'])]=get_or_create_category(conn,r['Category'])
            elif sheet=='Subcategories':
                subrefs[key(r['Category']),key(r['Subcategory'])]=get_or_create_subcategory(conn,refs['Categories'][key(r['Category'])],r['Subcategory'])
            elif sheet=='Projects':
                if action=='update': conn.execute('UPDATE projects SET grant_code=?,status=? WHERE project_id=?',(r['Grant Code'],r['Status'],r['ID'])); pk=r['ID']
                else: pk=conn.execute('INSERT INTO projects(project_name,grant_code,status) VALUES (?,?,?) RETURNING project_id',(r['Project'],r['Grant Code'],r['Status'])).fetchone()['project_id']
                refs[sheet][key(r['Project'])]=pk
            elif sheet=='Users':
                if action=='update': conn.execute('UPDATE users SET name=?,role=? WHERE user_id=?',(r['Name'],r['Role'],r['ID'])); pk=r['ID']
                else: pk=conn.execute('INSERT INTO users(name,role,email) VALUES (?,?,?) RETURNING user_id',(r['Name'],r['Role'],r['Email'])).fetchone()['user_id']
                refs[sheet][key(r['Email'])]=pk
        count=0
        for a in fresh['actions']:
            if a['action']=='unchanged': continue
            r=a['row']; fields={db_col:r[col] for col,db_col in FIELD_MAP.items()}
            fields.update(category_id=refs['Categories'].get(key(r['Category'])),
                          subcategory_id=subrefs.get((key(r['Category']),key(r['Subcategory']))),
                          user_id=refs['Users'].get(key(a['user_email'])),project_id=refs['Projects'].get(key(r['Project'])),
                          location_id=refs['Locations'][r['Location']])
            cols=list(fields); values=tuple(fields.values())
            if a['action']=='new':
                conn.execute(f'INSERT INTO items(internal_id,{",".join(cols)}) VALUES ({",".join("?" for _ in range(len(cols)+1))})',(r['ID'],*values))
            else:
                conn.execute(f'UPDATE items SET {",".join(c+"=?" for c in cols)},change_version=change_version+1 WHERE internal_id=?',(*values,r['ID']))
            count+=1
        conn.execute('''INSERT INTO import_log(file_hash,file_name,imported_by,row_count) VALUES (?,?,?,?)
            ON CONFLICT(file_hash) DO UPDATE SET imported_at=NOW(), imported_by=EXCLUDED.imported_by,row_count=EXCLUDED.row_count''',(h,filename,username,count))
        conn.commit(); return count
    except Exception:
        conn.rollback(); raise
    finally: conn.close()
