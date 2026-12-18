import streamlit as st
from db import get_connection
from inventory import load_items, filter_items, select_items
from views.item_form import item_form


def page_edit_item():
    st.title('Edit Item')
    if st.session_state.get('edit_notice'):
        st.success(st.session_state.pop('edit_notice'))
    mode = st.radio('Editing mode', ['Single item', 'Bulk edit'], horizontal=True)
    df = filter_items(load_items(), 'edit')
    ids = select_items(df, 'edit_selection')
    if not ids:
        return
    from views.checkout import transfer_form
    if transfer_form(ids, df):
        for k in list(st.session_state):
            if k.startswith('edit_selection_'):
                del st.session_state[k]
        st.rerun()
    if mode == 'Single item':
        if len(ids) != 1:
            st.info('Select exactly one item or choose Bulk edit.')
            return
        conn = get_connection()
        try:
            row = conn.execute('SELECT * FROM items WHERE internal_id=? AND deleted_at IS NULL',(ids[0],)).fetchone()
        finally:
            conn.close()
    else:
        row = None
    import hashlib
    key = 'edit_form_'+hashlib.sha256('|'.join(ids).encode()).hexdigest()[:16]+'_'+mode
    result = item_form(ids, key, row)
    if result:
        st.session_state['edit_notice'] = 'Changes saved.' if result == 'saved' else 'Editing cancelled.'
        # Reset selection widgets, preventing stale edits from applying to another set.
        for k in list(st.session_state):
            if k.startswith('edit_selection_'):
                del st.session_state[k]
        st.rerun()
