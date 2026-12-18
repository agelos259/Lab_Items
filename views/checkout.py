"""Charge/return actions embedded in Edit Item; no separate navigation page."""
import hashlib
import streamlit as st
from queries import fetch_lookup
from db import get_connection
from inventory import require_admin


def transfer_items(ids, action, location_id, user_id=None):
    require_admin()
    if not ids or action not in ('Χρέωση', 'Επιστροφή'):
        raise ValueError('Select items and an action.')
    if action == 'Χρέωση' and user_id is None:
        raise ValueError('Select a user.')
    conn = get_connection()
    try:
        expected = 'Available' if action == 'Χρέωση' else 'In Use'
        for iid in sorted(set(ids)):
            row = conn.execute('SELECT condition FROM items WHERE internal_id=? AND deleted_at IS NULL FOR UPDATE', (iid,)).fetchone()
            if not row or row['condition'] != expected:
                raise ValueError(f'{iid}: action requires {expected}. Refresh the selection.')
        for iid in ids:
            conn.execute('''UPDATE items SET user_id=?, location_id=?, condition=?,
                expected_return_date=NULL, change_version=change_version+1
                WHERE internal_id=?''', (user_id if action=='Χρέωση' else None, location_id,
                'In Use' if action=='Χρέωση' else 'Available', iid))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def transfer_form(ids, df):
    key = 'transfer_'+hashlib.sha256('|'.join(ids).encode()).hexdigest()[:16]
    with st.expander('Χρέωση / Επιστροφή', expanded=True):
        action = st.radio('Action', ['Χρέωση', 'Επιστροφή'], horizontal=True, key=key+'_action')
        expected = 'Available' if action == 'Χρέωση' else 'In Use'
        selected = df[df['ID'].isin(ids)]
        invalid = selected[selected['Condition'] != expected]
        if not invalid.empty:
            st.warning(f'Απαιτείται κατάσταση {expected}. Δεν μπορούν να συμπεριληφθούν: '+', '.join(invalid['ID']))
        locs = fetch_lookup('locations', 'location_id', 'location_name')
        users = fetch_lookup('users', 'user_id', 'name')
        if not locs:
            st.info('Add a location first.')
            return False
        with st.form(key+'_'+action):
            user = st.selectbox('Assign To', [None]+list(users), format_func=lambda i:users.get(i,'— Select user —')) if action=='Χρέωση' else None
            location = st.selectbox('New Location' if action=='Χρέωση' else 'Return To Location', [None]+list(locs), format_func=lambda i:locs.get(i,'— Select location —'))
            st.caption('Η χρέωση ορίζει In Use. Η επιστροφή ορίζει Available και αφαιρεί τη χρέωση στο άτομο.')
            confirm = st.checkbox(f'Επιβεβαιώνω: {action} {len(ids)} αντικειμένων')
            submit = st.form_submit_button('Confirm '+action, type='primary', disabled=not invalid.empty)
        if submit:
            if not confirm or location is None or (action=='Χρέωση' and user is None):
                st.error('Select a user/location and confirm the action.')
            else:
                try:
                    transfer_items(ids, action, location, user)
                except Exception as e:
                    st.error(str(e))
                else:
                    st.session_state['edit_notice'] = f'{action}: {len(ids)} item(s).'
                    return True
    return False
