import streamlit as st
from inventory import require_admin
from views.manage import page_manage
from views.accounts import page_manage_accounts


def page_administration():
    require_admin()
    st.title('Διαχείριση')
    lookups, accounts = st.tabs(['Στοιχεία εργαστηρίου', 'Λογαριασμοί πρόσβασης'])
    with lookups:
        page_manage()
    with accounts:
        page_manage_accounts()
