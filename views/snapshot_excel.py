"""Admin-only full snapshot download and safe restore preview."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import pandas as pd
import streamlit as st
from db import get_connection
from export_service import build_workbook
from snapshot_import import parse_workbook, DB_snapshot, preview, apply_import


def _admin():
    if not st.session_state.get('authenticated') or st.session_state.get('auth_role')!='admin':
        st.error('Admin access required.'); return False
    return True


def page_export_excel():
    if not _admin(): return
    st.title('Export Excel')
    st.caption('Full inventory and lookup data. Login accounts and deleted items are excluded.')
    conn=get_connection()
    try:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        data=DB_snapshot(conn)
        data['Import Log']=[dict(r) for r in conn.execute('''SELECT file_name AS "File", imported_at AS "Imported At",
            imported_by AS "Imported By",row_count AS "Items" FROM import_log ORDER BY imported_at''').fetchall()]
        content=build_workbook(data)
    except Exception as e:
        st.error(f'Export failed: {e}'); return
    finally: conn.close()
    st.metric('Active items',sum(not r['_deleted'] for r in data['Items']))
    st.download_button('Download full Excel',content,f'lab_inventory_{datetime.now():%Y-%m-%d_%H%M}.xlsx',
        mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',type='primary')


def page_import_export_file():
    if not _admin(): return
    st.title('Import Export File')
    st.caption('Restore an Excel export by LAB ID. Existing IDs are updated; new IDs are inserted. Items absent from the file are never deleted.')
    if st.session_state.get('snapshot_notice'):
        st.success(st.session_state.pop('snapshot_notice'))
    uploaded=st.file_uploader('Choose an exported .xlsx file',type=['xlsx'],key='snapshot_file')
    if not uploaded: return
    data=uploaded.getvalue(); digest=sha256(data).hexdigest()
    try:
        parsed=parse_workbook(data)
        conn=get_connection()
        try:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            db=DB_snapshot(conn)
            imported=conn.execute('SELECT row_count FROM import_log WHERE file_hash=?',(digest,)).fetchone()
        finally: conn.close()
        plan=preview(parsed,db)
    except Exception as e:
        st.error(f'Cannot preview file: {e}'); return
    previous=st.session_state.get('snapshot_preview')
    st.session_state['snapshot_preview']=(digest,plan)
    changed=previous is not None and previous[0]==digest and previous[1]!=plan
    if changed:
        st.warning('Database changed since the previous preview. Review the refreshed counts before applying.')
    counts=Counter(a['action'] for a in plan['actions'])
    new_lookup=sum(a=='new' for _,a,_ in plan['lookups']); updated_lookup=len(plan['lookups'])-new_lookup
    cols=st.columns(6)
    for c,label,n in zip(cols,['New items','Update','Unchanged','Problem rows','New lookups','Lookup updates'],
                         [counts['new'],counts['update'],counts['unchanged'],len(plan['problems']),new_lookup,updated_lookup]): c.metric(label,n)
    st.caption(f"{len(parsed['Items'])} item rows • {'Full snapshot' if parsed['full'] else 'Inventory-only export'} • No writes yet")
    fatal=any(p['Fatal'] for p in plan['problems'])
    if plan['problems']:
        st.error('Correct lookup errors before importing.' if fatal else 'Problematic item rows will be skipped.')
        st.dataframe(pd.DataFrame(plan['problems']),hide_index=True,width='stretch')
    if plan['lookups']:
        with st.expander('Lookup changes'):
            st.dataframe(pd.DataFrame([{'Sheet':s,'Action':a,**{k:v for k,v in r.items() if k!='ID'}} for s,a,r in plan['lookups']]),hide_index=True,width='stretch')
    with st.expander('Item preview',expanded=True):
        st.dataframe(pd.DataFrame([{'Action':a['action'],**a['row'],'Changed fields':', '.join(a['fields'])} for a in plan['actions']]),hide_index=True,width='stretch',height=400)
    repeat=False
    if imported:
        st.warning('This exact file has already been imported.')
        repeat=st.checkbox('Import anyway',key='snapshot_repeat_'+digest)
    skip=not plan['problems'] or st.checkbox('Skip problem rows and import only the valid rows',key='snapshot_skip_'+digest,disabled=fatal)
    can_apply=not fatal and skip and (not imported or repeat) and bool(counts['new']+counts['update']+len(plan['lookups']))
    if st.button('Apply import',type='primary',disabled=not can_apply,key='snapshot_apply_'+digest):
        if changed:
            st.error('Please review the refreshed preview and click Apply import again.')
            return
        try:
            n=apply_import(data,uploaded.name,st.session_state.get('auth_username','unknown'),plan,repeat)
        except Exception as e:
            st.error(f'Import rolled back: {e}')
        else:
            st.session_state['snapshot_notice']=f'Imported successfully: {n} items written; {counts["unchanged"]} unchanged; {len(plan["problems"])} problems skipped.'
            st.rerun()
