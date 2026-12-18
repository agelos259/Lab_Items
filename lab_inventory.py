"""
Lab Inventory Management System
================================
Entry point — run with:  python -m streamlit run lab_inventory.py
"""

import os
import streamlit as st

from style import apply_styles
from auth import seed_admin_account
from db import initialize_db
from views.login import page_login
from views.dashboard import page_dashboard
from views.all_items import page_all_items
from views.add_item import page_add_item
from views.edit_item import page_edit_item
from views.import_excel import page_import_excel
from views.snapshot_excel import page_export_excel, page_import_export_file
from views.bulk_delete import page_bulk_delete
from views.administration import page_administration


def main() -> None:
    st.set_page_config(
        page_title="Lab Inventory",
        page_icon="🔬",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    apply_styles()

    # Bootstrap DB once per session
    if not st.session_state.get("_db_ready"):
        initialize_db()
        seed_admin_account()
        st.session_state["_db_ready"] = True

    # ── Auth gate ─────────────────────────────────────────────────────────
    if not st.session_state.get("authenticated"):
        page_login()
        return

    if os.environ.get("INVENTORY_DEMO") == "1":
        st.warning("ΔΟΚΙΜΑΣΤΙΚΗ ΕΚΔΟΣΗ — μόνο τοπικά δοκιμαστικά δεδομένα")
    role     = st.session_state.get("auth_role", "viewer")
    username = st.session_state.get("auth_username", "")

    viewer_pages = {
        "Dashboard":   page_dashboard,
        "All Items":   page_all_items,
    }
    admin_pages = {
        "Add New Item":    page_add_item,
        "Edit Item":       page_edit_item,
        "Import Excel":    page_import_excel,
        "Export Excel":    page_export_excel,
        "Import Export File": page_import_export_file,
        "Bulk Delete":     page_bulk_delete,
        "Διαχείριση":      page_administration,
    }
    pages = viewer_pages if role == "viewer" else {**viewer_pages, **admin_pages}

    # ── Sidebar ───────────────────────────────────────────────────────────
    st.sidebar.title("Lab Inventory")
    st.sidebar.caption("PostgreSQL · Streamlit UI")
    st.sidebar.divider()
    from inventory import GROUPS
    from queries import fetch_df
    st.sidebar.selectbox("Equipment group", ["All"] + GROUPS, key="inventory_group")
    cats = fetch_df("SELECT category_name, equipment_group FROM categories ORDER BY category_name")
    group = st.session_state.get("inventory_group", "All")
    if group != "All":
        cats = cats[cats["equipment_group"] == group]
    options = ["All"] + cats["category_name"].tolist()
    if st.session_state.get("inventory_category", "All") not in options:
        st.session_state["inventory_category"] = "All"
    st.sidebar.selectbox("Category", options, key="inventory_category")
    subcats=fetch_df("""SELECT DISTINCT s.subcategory_name FROM subcategories s JOIN categories c ON c.category_id=s.category_id
        WHERE (?='All' OR c.category_name=?) AND (?='All' OR c.equipment_group=?) ORDER BY s.subcategory_name""",
        (st.session_state["inventory_category"],st.session_state["inventory_category"],group,group))
    suboptions=["All"]+subcats["subcategory_name"].tolist()
    if st.session_state.get("inventory_subcategory","All") not in suboptions:
        st.session_state["inventory_subcategory"]="All"
    st.sidebar.selectbox("Subcategory",suboptions,key="inventory_subcategory")
    selection = st.sidebar.radio("Navigate", list(pages.keys()), label_visibility="collapsed", width="stretch")
    st.sidebar.divider()
    st.sidebar.caption(f"Signed in as **{username}** ({role})")
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        st.rerun()

    pages[selection]()


if __name__ == "__main__":
    main()


