import hashlib
import io
import pandas as pd
import streamlit as st
from config import CONDITIONS
from db import get_connection
from queries import fetch_lookup, fetch_df
from import_service import (_parse_qty, _to_float, _sheet_hash, _load_sheet, _clean,
    import_sheet, FIELDS, PRICE_FIELDS, missing_fields, apply_defaults, validate_sheet,
    batch_items, batch_token, undo_batch, suggest_header_row, suggested_project_name, preview_columns)
from style import danger_button


def _clear_upload():
    st.session_state['upload_generation'] = st.session_state.get('upload_generation',0)+1
    st.session_state.pop('import_pending',None)


def _common_values(issues, key):
    defaults = {}
    with st.expander('Συμπλήρωση κοινών τιμών μόνο στα κενά', expanded=True):
        for issue in issues:
            field, label = issue['field'], issue['Field']
            if field == 'condition':
                value = st.selectbox(label, ['']+CONDITIONS, key=key+'_default_'+field)
            elif field in ['project_name','assigned_to']:
                table,id_col,name_col = ('projects','project_id','project_name') if field=='project_name' else ('users','user_id','name')
                options = ['']+sorted(set(fetch_lookup(table,id_col,name_col).values()))
                value = st.selectbox(label, options, key=key+'_default_'+field)
            elif field in PRICE_FIELDS:
                value = st.number_input(label, min_value=0.0, value=None, step=.01, key=key+'_default_'+field)
            elif field == 'quantity':
                value = st.number_input(label, min_value=1, value=None, step=1, key=key+'_default_'+field)
            else:
                value = st.text_input(label, key=key+'_default_'+field,
                    help='Return Date: YYYY-MM-DD' if field=='expected_return_date' else None)
            if _clean(value) is not None:
                defaults[field] = value
    return defaults


def _upload_page():
    if st.session_state.get('import_complete'):
        st.success(st.session_state['import_complete'])
        if st.button('OK'):
            st.session_state.pop('import_complete',None)
            st.rerun()
        return
    pending = st.session_state.get('import_pending')
    if pending:
        st.info(pending['message'])
        st.warning('Remaining sheets: '+', '.join(pending['remaining']))
        if pending['errors']:
            st.error('\n'.join(pending['errors']))
        a,b = st.columns(2)
        if a.button('Συνέχεια με τα υπόλοιπα φύλλα'):
            st.session_state.pop('import_pending',None)
            st.rerun()
        if b.button('Ολοκλήρωση και καθάρισμα αρχείου'):
            _clear_upload()
            st.session_state['import_complete'] = pending['message']+' Remaining sheets were not imported.'
            st.rerun()
        return
    projs = fetch_lookup('projects','project_id','project_name')
    generation = st.session_state.get('upload_generation',0)
    uploaded = st.file_uploader('Choose an .xlsx or .xls file', type=['xlsx','xls'], key=f'upload_{generation}')
    if not uploaded:
        return
    data = uploaded.getvalue()
    signature = hashlib.sha256(data).hexdigest()[:16]
    try:
        all_sheets = pd.ExcelFile(io.BytesIO(data)).sheet_names
        # Export snapshots must never go through the ordinary quantity-expanding import.
        for snapshot_sheet in ('Items','Inventory'):
            if snapshot_sheet in all_sheets:
                headers = set(pd.read_excel(io.BytesIO(data),sheet_name=snapshot_sheet,nrows=0).columns)
                if {'ID','Item Name','Category','Qty','Location'}.issubset(headers):
                    st.warning('This is an inventory export. Use Import Export File from the sidebar to preserve IDs and avoid duplicates.')
                    return
        sheets=[]
        for sheet in all_sheets:
            if sheet.casefold()=='categories':
                headers=pd.read_excel(io.BytesIO(data),sheet_name=sheet,nrows=0).columns
                if 'ΕΙΔΟΣ' in headers and 'ΥΠΟΚΑΤΗΓΟΡΙΑ' in headers:
                    st.caption('Categories: reference list, not inventory items.')
                    continue
            sheets.append(sheet)
    except Exception as e:
        st.error(f'Could not read file: {e}')
        return
    conn = get_connection()
    try:
        imported = {sheet:conn.execute('SELECT row_count FROM import_log WHERE file_hash=?',(_sheet_hash(data,sheet),)).fetchone() for sheet in sheets}
    finally:
        conn.close()
    st.subheader('Ρυθμίσεις για όλα τα φύλλα')
    accept_optional = st.checkbox('Αποδοχή προαιρετικών κενών πεδίων σε όλα τα επιλεγμένα φύλλα',
        key=f'{generation}_{signature}_accept_optional')
    fill_unknown = st.checkbox('Συμπλήρωση άγνωστης τοποθεσίας ως Unknown (μόνο στα κενά)',
        value=True,key=f'{generation}_{signature}_unknown')
    st.caption('Τα υπάρχοντα στοιχεία του Excel διατηρούνται. Τα Projects προτείνονται από το όνομα του φύλλου και δημιουργούνται μόνο κατά την εισαγωγή, εφόσον δεν υπάρχουν.')
    st.caption('Κάθε τεμάχιο αποκτά δικό του ID. Οι συνολικές τιμές γραμμής επιμερίζονται στα τεμάχια χωρίς πολλαπλασιασμό του κόστους. Οι διακριτοί S/N ανά γραμμή μοιράζονται μόνο όταν αντιστοιχούν ακριβώς στην ποσότητα.')
    summary_placeholder = st.empty()
    configs = {}
    unready = []
    summary = []
    for sheet in sheets:
        key = f'{generation}_{signature}_{sheet}'
        with st.expander('Sheet: '+sheet,expanded=False):
            if imported[sheet]:
                st.info(f"Already imported ({imported[sheet]['row_count']} items).")
                repeat = st.checkbox('Import again anyway', key=key+'_repeat')
                include = repeat
            else:
                repeat = False
                overlap = sheet=='PEP-PSMART' and 'Αντίγραφο του PEP-PSMART' in sheets
                aggregate = sheet.casefold()=='συνολικα filamment'.casefold()
                if overlap or aggregate:
                    st.warning('This sheet overlaps other inventory or summarizes stock. Excluded by default to avoid duplicate imports.')
                include = st.checkbox('Include this sheet', value=not(overlap or aggregate), key=key+'_include')
            if not include:
                continue
            suggested = suggested_project_name(sheet)
            existing = [i for i,name in projs.items() if name == suggested]
            project_options = [None] + list(projs)
            project = st.selectbox('Project',project_options,
                index=project_options.index(existing[0]) if len(existing)==1 else 0,
                format_func=lambda i: 'Νέο Project: '+suggested if i is None else projs[i],
                key=key+'_project')
            new_project = None
            if project is None:
                new_project = st.text_input('Όνομα νέου Project',value=suggested,key=key+'_new_project').strip()
            project_name = new_project if project is None else projs[project]
            header = st.number_input('Header row (0 = first row)',min_value=0,max_value=10,value=suggest_header_row(data,sheet),key=key+'_header')
            try:
                df,bad = _load_sheet(data,sheet,int(header))
                if df is None:
                    raise ValueError('Item Name column ΜΟΝΤΕΛΟ / Item Name not found. Columns: '+', '.join(bad))
                if df.empty:
                    raise ValueError('No data rows found.')
                # Project is explicitly chosen above; use it for empty project cells.
                df = apply_defaults(df, {'project_name':project_name})
                unknown_count = len(df) if 'location_name' not in df else int(df['location_name'].map(_clean).isna().sum())
                if fill_unknown:
                    df = apply_defaults(df, {'location_name':'Unknown'})
                    if unknown_count:
                        st.caption(f'{unknown_count} γραμμές χωρίς τοποθεσία → Unknown')
                issues = missing_fields(df)
                ready = bool(project_name)
                if issues:
                    st.warning(f'Το φύλλο «{sheet}» έχει ελλείψεις. Έλεγξε τα πεδία και τον αριθμό εγγραφών πριν συνεχίσεις.')
                    st.dataframe(pd.DataFrame(issues).drop(columns='field'),hide_index=True,width='stretch',row_height=40)
                    st.caption('Η στήλη ΜΟΝΤΕΛΟ του παλιού Excel αντιστοιχεί στο Item Name. Το ξεχωριστό Model διαβάζεται από MODEL / Model / ΜΟΝΤΕΛΟ ΣΥΣΚΕΥΗΣ.')
                    choice = st.radio('Ενέργεια για τις ελλείψεις',
                        ['Χρήση κοινής επιλογής','Συνέχεια με κενά πεδία','Συμπλήρωση κοινών τιμών','Ακύρωση / διόρθωση Excel'],key=key+'_missing_action')
                    ready = ready and (choice in ['Συνέχεια με κενά πεδία','Συμπλήρωση κοινών τιμών']
                        or (choice == 'Χρήση κοινής επιλογής' and accept_optional))
                    if choice == 'Συμπλήρωση κοινών τιμών':
                        df = apply_defaults(df, _common_values(issues,key))
                    if choice == 'Ακύρωση / διόρθωση Excel':
                        st.info('Δεν θα εισαχθεί αυτό το φύλλο. Διόρθωσε το Excel και ανέβασέ το ξανά, ή αφαίρεσέ το από την επιλογή.')
                        if st.button('Καθαρισμός αρχείου',key=key+'_cancel'):
                            _clear_upload()
                            st.rerun()
                    st.caption('Τα προαιρετικά στοιχεία που λείπουν μένουν κενά. Qty χωρίς τιμή → 1 ανά γραμμή. Condition χωρίς τιμή → Available (In Use αν έχει Assigned To). Item Name και Location απαιτούν τιμή.')
                errors = validate_sheet(df)
                if not project_name:
                    errors.append('Project name is required.')
                allowed_projects = set(projs.values()) | ({new_project} if new_project else set())
                unknown_projects = set(df.get('project_name',pd.Series(dtype=str)).dropna().map(_clean)) - allowed_projects - {None}
                if unknown_projects:
                    errors.append('Unknown Project values in Excel: '+', '.join(sorted(unknown_projects)))
                if errors:
                    st.error('\n'.join(errors[:10]))
                    if len(errors)>10:
                        st.caption(f'{len(errors)} errors in total.')
                    ready = False
                st.dataframe(preview_columns(df),hide_index=True,width='stretch',row_height=40,height=360)
                item_count = sum(_parse_qty(r.get("quantity",1)) for _,r in df.iterrows())
                st.caption(f'{len(df)} rows → {item_count} items')
                if issues and ready and choice != 'Χρήση κοινής επιλογής':
                    preview_signature = hashlib.sha256(df.to_json().encode()).hexdigest()[:16]
                    ready = st.checkbox('Επιβεβαιώνω τις ελλείψεις και τις τιμές της προεπισκόπησης',key=key+'_confirm_'+preview_signature)
                summary.append({'Φύλλο':sheet,'Project':project_name or '—','Γραμμές':len(df),'Τεμάχια':item_count,
                    'Unknown':unknown_count if fill_unknown else 0,'Κατάσταση':'Έτοιμο' if ready else 'Έλεγχος'})
                if ready:
                    configs[sheet] = (df,project,repeat,new_project)
                else:
                    unready.append(sheet)
            except Exception as e:
                unready.append(sheet)
                st.error(str(e))
                summary.append({'Φύλλο':sheet,'Project':'—','Γραμμές':0,'Τεμάχια':0,'Unknown':0,'Κατάσταση':'Σφάλμα'})
    if summary:
        with summary_placeholder.container():
            st.subheader('Σύνοψη προεπισκόπησης')
            a,b,c = st.columns(3)
            a.metric('Επιλεγμένα φύλλα',len(summary))
            b.metric('Γραμμές Excel',sum(r['Γραμμές'] for r in summary))
            c.metric('Τεμάχια',sum(r['Τεμάχια'] for r in summary))
            st.dataframe(pd.DataFrame(summary),hide_index=True,width='stretch')
            st.caption('Άνοιξε οποιοδήποτε φύλλο για να δεις όλες τις εγγραφές, κατηγορίες, υποκατηγορίες και να αλλάξεις τις επιλογές του.')
    if unready:
        st.info('Review selected sheets before import: '+', '.join(unready))
    if configs and st.button('Import Selected Sheets',type='primary',disabled=bool(unready)):
        successes,errors = [],[]
        created = skipped = 0
        for sheet,(df,project,repeat,new_project) in configs.items():
            try:
                count,skip = import_sheet(data,uploaded.name,sheet,df,project,st.session_state.get('auth_username','unknown'),repeat,new_project)
                successes.append(sheet)
                created += count
                skipped += skip
            except Exception as e:
                errors.append(f'{sheet}: {e}')
        remaining = [s for s in configs if s not in successes]
        message = f'Created {created} items; {skipped} rows skipped. Imported sheets: '+(', '.join(successes) or 'none')
        if remaining:
            st.session_state['import_pending'] = {'message':message,'remaining':remaining,'errors':errors}
        else:
            _clear_upload()
            st.session_state['import_complete'] = message
        st.rerun()


def _history_page():
    history = fetch_df('''SELECT b.batch_id AS "ID", b.file_name AS "File", b.sheet_name AS "Sheet",
        b.imported_at AS "Date", b.imported_by AS "User", b.row_count AS "Created",
        COUNT(i.internal_id) FILTER (WHERE i.deleted_at IS NULL) AS "Active",
        COUNT(i.internal_id) FILTER (WHERE i.deleted_at IS NOT NULL) AS "In Trash"
        FROM import_batches b LEFT JOIN import_batch_items bi ON bi.batch_id=b.batch_id
        LEFT JOIN items i ON i.internal_id=bi.internal_id
        GROUP BY b.batch_id ORDER BY b.imported_at DESC,b.batch_id DESC''')
    legacy = fetch_df('''SELECT l.file_name AS "File",l.imported_at AS "Date",l.row_count AS "Created"
        FROM import_log l WHERE NOT EXISTS(SELECT 1 FROM import_batches b WHERE b.import_id=l.import_id)
        ORDER BY l.imported_at DESC''')
    if not legacy.empty:
        st.info('Παλιότερες εισαγωγές: δεν υπάρχει σύνδεση με συγκεκριμένα αντικείμενα, οπότε η αναίρεση από το ιστορικό δεν είναι διαθέσιμη. Χρησιμοποίησε το All Items.')
        st.dataframe(legacy,hide_index=True,width='stretch',row_height=40)
    if history.empty:
        st.info('No tracked imports yet.')
        return
    st.dataframe(history,hide_index=True,width='stretch',row_height=40)
    bid = st.selectbox('Εισαγωγή για αναίρεση',history['ID'].tolist(),
        format_func=lambda i: f"#{i} — {history.set_index('ID').loc[i,'File']} / {history.set_index('ID').loc[i,'Sheet']}",key='undo_batch')
    rows = batch_items(int(bid))
    active = [r for r in rows if r['deleted_at'] is None]
    if not active:
        st.info('All items from this import are already in trash or no longer exist.')
        return
    token = batch_token(rows)
    ordinary = [r['internal_id'] for r in active if not r['changed'] and not r['charged']]
    protected = [r for r in active if r['changed'] or r['charged']]
    selected = st.multiselect('Αντικείμενα χωρίς μεταγενέστερες αλλαγές',ordinary,default=ordinary,key='undo_plain_'+token)
    if protected:
        st.warning(f'{len(protected)} αντικείμενα έχουν τροποποιηθεί ή χρεωθεί σε άτομο. Επίλεξε ρητά ποια θέλεις να συμπεριλάβεις.')
        st.dataframe(pd.DataFrame([{'ID':r['internal_id'],'Item Name':r['item_name'],
            'Modified':r['changed'],'Assigned':r['charged'],'Condition':r['condition']} for r in protected]),
            hide_index=True,width='stretch',row_height=40)
        selected += st.multiselect('Συμπερίληψη τροποποιημένων / χρεωμένων αντικειμένων',
            [r['internal_id'] for r in protected],default=[],key='undo_changed_'+token)
    st.caption('Η αναίρεση μεταφέρει αντικείμενα στον κάδο. Η επαναφορά γίνεται από All Items → Κάδος. Κατηγορίες και τοποθεσίες διατηρούνται.')
    confirm = st.checkbox(f'Επιβεβαιώνω τη μεταφορά {len(selected)} αντικειμένων στον κάδο',key='undo_confirm_'+token+'_'+'_'.join(selected))
    if danger_button('Αναίρεση εισαγωγής',key='undo_import',disabled=not selected or not confirm):
        try:
            n = undo_batch(int(bid), selected, token)
        except Exception as e:
            st.error(str(e))
        else:
            st.session_state['import_history_notice'] = f'Moved {n} item(s) to trash.'
            st.rerun()


def page_import_excel():
    st.title('Import from Excel')
    if st.session_state.get('import_history_notice'):
        st.success(st.session_state.pop('import_history_notice'))
    upload,history = st.tabs(['Import Excel','Ιστορικό εισαγωγών'])
    with upload:
        _upload_page()
    with history:
        _history_page()
