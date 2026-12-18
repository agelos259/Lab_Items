import streamlit as st
import psycopg2

from config import CONDITIONS
from db import get_connection
from queries import fetch_df
from style import danger_button
from inventory import load_items, select_items, move_to_trash, require_admin


def _bulk_delete_panel(
    df,
    id_col: str,
    label_col: str,
    table: str,
    editor_key: str,
    label_singular: str,
    db_id_col: str | None = None,
) -> None:
    if df.empty:
        st.info(f"No {label_singular.lower()}s found.")
        return

    df = df.copy().reset_index(drop=True)
    count_col = 'Items Linked' if 'Items Linked' in df else 'Items Assigned'
    blocked = df[df[count_col] > 0]
    if not blocked.empty:
        st.caption('Συνδεδεμένα αντικείμενα (περιλαμβάνεται ο κάδος) — δεν επιτρέπεται διαγραφή:')
        st.dataframe(blocked, hide_index=True, width='stretch', row_height=40)
    df = df[df[count_col] == 0]
    st.button('Καθαρισμός φίλτρων', key=editor_key+'_reset', on_click=lambda: st.session_state.pop(editor_key+'_search', None))
    from inventory import search_frame
    search = st.text_input("Search", key=editor_key+"_search")
    df = search_frame(df, search, fields=list(df.columns))
    if search:
        st.caption("Ενεργά φίλτρα: Search: "+search)
    from inventory import select_items
    selected_ids = select_items(df.rename(columns={id_col:"ID", label_col:"Item Name"}), editor_key)
    label_by_id = dict(zip(df[id_col],df[label_col]))
    selected_labels = [f"{rid} — {label_by_id[rid]}" for rid in selected_ids]
    n            = len(selected_ids)
    st.caption(f"{n} of {len(df)} {label_singular.lower()}(s) selected")

    if n == 0:
        return

    st.warning(
        f"About to permanently delete **{n} {label_singular.lower()}(s)**: "
        + ", ".join(f"`{lbl.split(' — ', 1)[-1]}`" for lbl in selected_labels)
    )
    confirm = st.checkbox(
        f"Yes, delete these {n} {label_singular.lower()}(s)", key=f"{editor_key}_chk_"+"_".join(map(str, selected_ids))
    )

    if danger_button(f"Delete {n} Selected {label_singular}(s)",
                     disabled=not confirm, key=f"{editor_key}_btn"):
        real_id_col = db_id_col if db_id_col else id_col
        conn        = get_connection()
        deleted, failed = [], []
        try:
            for rid, lbl in zip(selected_ids, selected_labels):
                display = lbl.split(" — ", 1)[-1]
                try:
                    conn.execute(f"DELETE FROM {table} WHERE {real_id_col} = ?", (rid,))
                    conn.commit()
                    deleted.append(display)
                except psycopg2.Error:
                    conn.rollback()
                    failed.append(display)
        finally:
            conn.close()

        if deleted:
            st.success(f"Deleted {len(deleted)}: {', '.join(deleted)}")

        if failed:
            st.error(
                f"Could not delete {len(failed)} (still referenced by items): "
                + ", ".join(failed)
            )
        if deleted:
            st.rerun()


def page_bulk_delete() -> None:
    require_admin()
    st.title("Bulk Delete")
    st.markdown(
        "Tick the **Select** checkbox on the rows you want to remove, "
        "then confirm and click the delete button."
    )

    tab_cats, tab_locs, tab_users, tab_projs = st.tabs(
        ["Categories", "Locations", "Users", "Projects"]
    )

    with tab_cats:
        df_cats = fetch_df(
            """SELECT c.category_id, c.category_name AS "Category Name",
                      COUNT(i.internal_id) AS "Items Linked"
               FROM categories c
               LEFT JOIN items i ON i.category_id = c.category_id
               GROUP BY c.category_id ORDER BY c.category_name"""
        )
        blocked = df_cats[df_cats["Items Linked"] > 0]
        if not blocked.empty:
            st.warning("Categories with items linked cannot be deleted: "
                       + ", ".join(f"**{r}**" for r in blocked["Category Name"].tolist()))
        with st.expander('Προβολή αντικειμένων κατηγορίας', expanded=True):
            if not df_cats.empty:
                cid = st.selectbox('Category', df_cats['category_id'].tolist(),
                    format_func=lambda i: df_cats.set_index('category_id').loc[i, 'Category Name'], key='bd_category_items')
                name = df_cats.set_index('category_id').loc[cid, 'Category Name']
                st.caption('Επιλέγεις αντικείμενα για μεταφορά στον κάδο. Η κατηγορία διατηρείται όσο έχει συνδέσεις, ακόμη και στον κάδο.')
                items = load_items()
                items = items[items['Category'] == name]
                st.button('Καθαρισμός φίλτρων', key='bd_category_reset',
                    on_click=lambda: st.session_state.pop('bd_category_search', None))
                query = st.text_input('Search all item fields', key='bd_category_search')
                from inventory import search_frame
                ids = select_items(search_frame(items, query), 'bd_category_item_selection')
                if ids:
                    confirm = st.checkbox(f'Επιβεβαιώνω τη μεταφορά {len(ids)} αντικειμένων στον κάδο', key='bd_category_confirm_'+'_'.join(ids))
                    if danger_button('Διαγραφή επιλεγμένων', key='bd_category_trash', disabled=not confirm):
                        move_to_trash(ids)
                        st.rerun()
        _bulk_delete_panel(df_cats, "category_id", "Category Name", "categories", "bd_cats", "Category")

    with tab_locs:
        df_locs = fetch_df(
            """SELECT l.location_id, l.location_name AS "Location Name",
                      COUNT(i.internal_id) AS "Items Assigned"
               FROM locations l
               LEFT JOIN items i ON i.location_id = l.location_id
               GROUP BY l.location_id ORDER BY l.location_name"""
        )
        blocked = df_locs[df_locs["Items Assigned"] > 0]
        if not blocked.empty:
            st.warning("Locations with items cannot be deleted: "
                       + ", ".join(f"**{r}**" for r in blocked["Location Name"].tolist()))
        _bulk_delete_panel(df_locs, "location_id", "Location Name", "locations", "bd_locs", "Location")

    with tab_users:
        df_users = fetch_df(
            """SELECT u.user_id, u.name AS "Name", u.role AS "Role", u.email AS "Email",
                      COUNT(i.internal_id) AS "Items Assigned"
               FROM users u
               LEFT JOIN items i ON i.user_id = u.user_id
               GROUP BY u.user_id ORDER BY u.name"""
        )
        blocked = df_users[df_users["Items Assigned"] > 0]
        if not blocked.empty:
            st.warning("Users with items assigned cannot be deleted: "
                       + ", ".join(f"**{r}**" for r in blocked["Name"].tolist()))
        _bulk_delete_panel(df_users, "user_id", "Name", "users", "bd_users", "User")

    with tab_projs:
        df_projs = fetch_df(
            """SELECT p.project_id, p.project_name AS "Project Name",
                      p.grant_code AS "Grant Code", p.status AS "Status",
                      COUNT(i.internal_id) AS "Items Linked"
               FROM projects p
               LEFT JOIN items i ON i.project_id = p.project_id
               GROUP BY p.project_id ORDER BY p.project_name"""
        )
        blocked = df_projs[df_projs["Items Linked"] > 0]
        if not blocked.empty:
            st.warning("Projects with items cannot be deleted: "
                       + ", ".join(f"**{r}**" for r in blocked["Project Name"].tolist()))
        _bulk_delete_panel(df_projs, "project_id", "Project Name", "projects", "bd_projs", "Project")

