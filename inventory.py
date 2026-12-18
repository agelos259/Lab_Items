"""Shared search, classification and explicit transactional item actions."""
import re
import unicodedata
from difflib import SequenceMatcher
import pandas as pd
import streamlit as st
from db import get_connection
from queries import fetch_df, ITEMS_FULL_QUERY

GROUPS = ['Βασικός εξοπλισμός', 'Δευτερεύων εξοπλισμός']
SEARCH_FIELDS = ['ID', 'Item Name', 'Model', 'S/N', 'Category', 'Subcategory', 'Location', 'Project', 'Assigned To']
PRIMARY_CATEGORIES = {'laptop', 'laptops', 'pc', 'pcs', 'desktop', 'desktops', 'display', 'displays', 'monitor', 'monitors', 'tablet', 'tablets', 'phone', 'phones', 'smartphone', 'smartphones', 'mouse', 'mice', 'keyboard', 'keyboards', 'printer', 'printers', '3d printer', '3d printers', '3dprinter', '3dprinters'}
PRIMARY_CATEGORIES.add('pc part')
EDIT_FIELDS = {'item_name','category_id','category','subcategory_id','condition','location_id','project_id','user_id','model','manufacturer_sn','quantity','received','unit_price_ex_vat','unit_price_inc_vat','total_price_ex_vat','total_price_inc_vat','expected_return_date'}


def normalize(value):
    if value is None or pd.isna(value):
        return ''
    return ''.join(c for c in unicodedata.normalize('NFD', str(value).casefold()) if not unicodedata.combining(c))


def search_frame(df, query, fields=None):
    """All terms must match somewhere; short identifiers stay literal."""
    terms = re.findall(r'[\w-]+', normalize(query))
    if not terms or df.empty:
        return df.copy()
    columns = [c for c in (fields or SEARCH_FIELDS) if c in df.columns]
    def matches(row):
        texts = [normalize(row[c]) for c in columns]
        words = re.findall(r'[\w-]+', ' '.join(texts))
        return all(any(term in t for t in texts) or (
            len(term) >= 4 and not any(c.isdigit() for c in term) and any(
                abs(len(term)-len(w)) <= 2 and SequenceMatcher(None, term, w).ratio() >= .72
                for w in words)
        ) for term in terms)
    return df.loc[df.apply(matches, axis=1)].copy()


def load_items(trash=False):
    return fetch_df(ITEMS_FULL_QUERY + (' WHERE i.deleted_at IS NOT NULL' if trash else ' WHERE i.deleted_at IS NULL') + ' ORDER BY i.internal_id')


def clear_filters(key):
    st.session_state['inventory_group'] = 'All'
    st.session_state['inventory_category'] = 'All'
    st.session_state['inventory_subcategory'] = 'All'
    for suffix in ['search', 'Project', 'Condition', 'Location']:
        st.session_state.pop(key+'_'+suffix, None)
    for selection in ['all_items_selection_', 'edit_selection_']:
        for k in list(st.session_state):
            if k.startswith(selection):
                del st.session_state[k]


def filter_items(df, key, search=True):
    st.button('Καθαρισμός φίλτρων', key=key+'_reset', on_click=clear_filters, args=(key,))
    group = st.session_state.get('inventory_group', 'All')
    category = st.session_state.get('inventory_category', 'All')
    subcategory = st.session_state.get('inventory_subcategory','All')
    active = []
    if group != 'All':
        df = df[df['Equipment Group'] == group]
        active.append('Equipment group: '+group)
    if category != 'All':
        df = df[df['Category'] == category]
        active.append('Category: '+category)
    if subcategory != 'All' and 'Subcategory' in df:
        df=df[df['Subcategory']==subcategory]
        active.append('Subcategory: '+subcategory)
    cols = st.columns(4 if search else 3)
    query = cols[0].text_input('Search all item fields', key=key+'_search') if search else ''
    if query:
        active.append('Search: '+query)
    for col, field in zip(cols[1:] if search else cols, ['Project','Condition','Location']):
        options = ['All'] + sorted(df[field].dropna().unique().tolist())
        field_key = key+'_'+field
        if st.session_state.get(field_key, 'All') not in options:
            st.session_state[field_key] = 'All'
        value = col.selectbox(field, options, key=field_key)
        if value != 'All':
            df = df[df[field] == value]
            active.append(field+': '+value)
    if active:
        st.caption('Ενεργά φίλτρα: '+' · '.join(active))
    return search_frame(df, query) if search else df


def select_items(df, key, grouped=False, columns=None, blocked_ids=None):
    if df.empty:
        st.info('No matching items.')
        return []
    blocked_ids = set(blocked_ids or [])
    if grouped:
        fields=dict(Count=('ID','size'), Category=('Category',lambda x:', '.join(sorted(set(x)))), Location=('Location', lambda x:', '.join(sorted(set(x)))))
        if 'Subcategory' in df:
            fields['Subcategory']=('Subcategory',lambda x:', '.join(sorted(set(x))))
        display = df.groupby('Item Name', sort=False).agg(**fields).reset_index()
    else:
        display = df.copy()
    display.insert(0, 'Select', False)
    import hashlib
    signature = hashlib.sha256(('|'.join(df['ID'].astype(str))+'|'+str(sorted(map(str,blocked_ids)))).encode()).hexdigest()[:16]
    state_key = f'{key}_{signature}_{grouped}'
    left, right, _ = st.columns([1,1,5])
    if left.button('Select all', key=state_key+'_all'):
        st.session_state[state_key+'_default'] = True
        st.session_state.pop(state_key, None)
    if right.button('Clear selection', key=state_key+'_clear'):
        st.session_state[state_key+'_default'] = False
        st.session_state.pop(state_key, None)
    display['Select'] = st.session_state.get(state_key+'_default', False)
    if blocked_ids and not grouped:
        display.loc[display['ID'].isin(blocked_ids), 'Select'] = False
    from style import style_frame
    editor_options = dict(hide_index=True, width='stretch',
        disabled=[c for c in display if c != 'Select'],
        column_config={'Select': st.column_config.CheckboxColumn('Select', width='small')},
        key=state_key, row_height=40)
    if columns is not None and not grouped:
        editor_options['column_order'] = ['Select']+[c for c in columns if c in display]
    edited = st.data_editor(style_frame(display), **editor_options)
    picked = edited.loc[edited['Select']]
    ids = df.loc[df['Item Name'].isin(picked['Item Name']), 'ID'].tolist() if grouped else picked['ID'].tolist()
    ids = [iid for iid in ids if iid not in blocked_ids]
    st.caption(f'{len(ids)} item(s) selected')
    return ids


def require_admin():
    if not st.session_state.get('authenticated') or st.session_state.get('auth_role') != 'admin':
        raise PermissionError('Administrator access required.')


def update_items(ids, changes):
    require_admin()
    if not ids or not changes:
        raise ValueError('Select items and fields to change.')
    if not set(changes) <= EDIT_FIELDS:
        raise ValueError('Unsupported field.')
    if 'item_name' in changes and not str(changes['item_name']).strip():
        raise ValueError('Item name is required.')
    conn = get_connection()
    try:
        if 'category_id' in changes:
            cat = conn.execute('SELECT category_name FROM categories WHERE category_id=?', (changes['category_id'],)).fetchone()
            if not cat:
                raise ValueError('Category not found.')
            changes = {**changes, 'category': cat['category_name']}
        for iid in ids:
            current=conn.execute('SELECT category_id,subcategory_id FROM items WHERE internal_id=? AND deleted_at IS NULL FOR UPDATE',(iid,)).fetchone()
            if not current:
                raise ValueError(f'Item not available: {iid}')
            updated=dict(changes)
            parent=updated.get('category_id',current['category_id'])
            if 'category_id' in updated and parent!=current['category_id'] and 'subcategory_id' not in updated:
                updated['subcategory_id']=None
            sid=updated.get('subcategory_id',current['subcategory_id'])
            if sid is not None and not conn.execute('SELECT subcategory_id FROM subcategories WHERE subcategory_id=? AND category_id=?',(sid,parent)).fetchone():
                raise ValueError('Selected subcategory does not belong to the category.')
            assignments=', '.join(f'{field}=?' for field in updated)
            conn.execute(f'UPDATE items SET {assignments}, change_version=change_version+1 WHERE internal_id=? AND deleted_at IS NULL', (*updated.values(), iid))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def move_to_trash(ids, restore=False):
    require_admin()
    conn = get_connection()
    try:
        for iid in ids:
            conn.execute('UPDATE items SET deleted_at=' + ('NULL' if restore else 'NOW()') + ' WHERE internal_id=?', (iid,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
