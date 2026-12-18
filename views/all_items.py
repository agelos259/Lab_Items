import streamlit as st
from db import get_connection
from inventory import load_items, filter_items, select_items, move_to_trash
from views.item_form import item_form
from style import danger_button, style_frame


def page_all_items():
    st.title('All Items')
    if st.session_state.get('items_notice'):
        st.success(st.session_state.pop('items_notice'))
    admin = st.session_state.get('auth_role') == 'admin'
    trash = st.radio('View', ['Inventory', 'Κάδος'], horizontal=True) == 'Κάδος' if admin else False
    all_records = load_items(trash)
    df = filter_items(all_records, 'all_items')
    grouped = st.toggle('Group by name', value=False)
    columns = list(df.columns)
    basic = ['ID','Item Name','Category','Subcategory','Condition','Assigned To','Location']
    with st.expander('Επιλογή στηλών'):
        visible = st.multiselect('Columns', columns, default=basic, key='all_visible_columns')
    with st.expander('Περισσότερα'):
        if not df.empty:
            details_id = st.selectbox('Item', df['ID'].tolist(), format_func=lambda i: i+' — '+str(df.loc[df['ID']==i,'Item Name'].iloc[0]), key='all_details')
            details = df[df['ID']==details_id].iloc[0].rename_axis('Field').reset_index(name='Value')
            details['Value'] = details['Value'].fillna('—').astype(str)
            st.dataframe(details, hide_index=True, width='stretch', row_height=40)
        else:
            st.info('No matching items.')
    if not admin:
        if grouped and not df.empty:
            st.dataframe(df.groupby('Item Name').size().reset_index(name='Count'), hide_index=True)
        else:
            st.dataframe(style_frame(df), column_order=visible, hide_index=True, width='stretch', row_height=40)
        return
    ids = select_items(df, 'all_items_selection', grouped, columns=visible)
    if trash:
        if ids and st.button(f'Επαναφορά {len(ids)} αντικειμένων'):
            move_to_trash(ids, restore=True)
            st.session_state['items_notice'] = f'Restored {len(ids)} item(s).'
            st.rerun()
        return
    if ids:
        confirm = st.checkbox(f'Επιβεβαιώνω τη μεταφορά {len(ids)} αντικειμένων στον κάδο', key='trash_confirm_'+'_'.join(ids))
        if danger_button('Διαγραφή επιλεγμένων', key='all_trash', disabled=not confirm):
            move_to_trash(ids)
            st.session_state['items_notice'] = f'Moved {len(ids)} item(s) to trash.'
            st.rerun()
        if len(ids) == 1:
            if st.button('Quick Edit'):
                st.session_state['quick_item'] = ids[0]
        else:
            st.caption('For bulk editing, open Edit Item.')
    iid = st.session_state.get('quick_item')
    if iid and iid in df['ID'].tolist():
        conn = get_connection()
        try:
            row = conn.execute('SELECT * FROM items WHERE internal_id=? AND deleted_at IS NULL',(iid,)).fetchone()
        finally:
            conn.close()
        with st.container(border=True):
            result = item_form([iid], 'quick_'+iid, row)
        if result:
            if result == 'saved':
                st.session_state['items_notice'] = 'Changes saved.'
            st.session_state.pop('quick_item', None)
            st.rerun()
    elif iid:
        st.session_state.pop('quick_item', None)
