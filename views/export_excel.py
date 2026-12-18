"""
Export the whole inventory database to a single Excel workbook.
One sheet per table; login accounts are left out (they hold password hashes).
"""

import io
from datetime import datetime

import pandas as pd
import streamlit as st

from queries import fetch_df


_ITEMS_EXPORT_QUERY = """
SELECT
    i.internal_id                               AS "ID",
    i.item_name                                 AS "Item Name",
    i.model                                     AS "Model",
    COALESCE(cat.category_name, i.category)     AS "Category",
    i.manufacturer_sn                           AS "S/N",
    i.quantity                                  AS "Qty",
    i.condition                                 AS "Condition",
    i.received                                  AS "Received",
    u.name                                      AS "Assigned To",
    p.project_name                              AS "Project",
    l.location_name                             AS "Location",
    i.unit_price_ex_vat                         AS "Unit (ex VAT)",
    i.unit_price_inc_vat                        AS "Unit (inc VAT)",
    i.total_price_ex_vat                        AS "Total (ex VAT)",
    i.total_price_inc_vat                       AS "Total (inc VAT)",
    i.expected_return_date                      AS "Return Date"
FROM items i
LEFT JOIN categories cat ON i.category_id = cat.category_id
LEFT JOIN users      u   ON i.user_id     = u.user_id
LEFT JOIN projects   p   ON i.project_id  = p.project_id
LEFT JOIN locations  l   ON i.location_id = l.location_id
ORDER BY CAST(SUBSTR(i.internal_id, 5) AS INTEGER)
"""

_SHEETS = {
    "Items": _ITEMS_EXPORT_QUERY,
    "Projects": 'SELECT project_id AS "ID", project_name AS "Project", '
                'grant_code AS "Grant Code", status AS "Status" '
                "FROM projects ORDER BY project_name",
    "Locations": 'SELECT location_id AS "ID", location_name AS "Location" '
                 "FROM locations ORDER BY location_name",
    "Categories": 'SELECT category_id AS "ID", category_name AS "Category" '
                  "FROM categories ORDER BY category_name",
    "Users": 'SELECT user_id AS "ID", name AS "Name", role AS "Role", email AS "Email" '
             "FROM users ORDER BY name",
    "Import Log": 'SELECT file_name AS "File", imported_at AS "Imported At", '
                  'imported_by AS "Imported By", row_count AS "Items" '
                  "FROM import_log ORDER BY imported_at DESC",
}


def _strip_timezones(df: pd.DataFrame) -> pd.DataFrame:
    """Excel cannot store timezone-aware datetimes."""
    for col in df.columns:
        if isinstance(df[col].dtype, pd.DatetimeTZDtype):
            df[col] = df[col].dt.tz_localize(None)
    return df


def build_workbook() -> tuple[bytes, dict[str, int]]:
    """Return the .xlsx bytes and the row count per sheet."""
    buf = io.BytesIO()
    counts = {}
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet, query in _SHEETS.items():
            df = _strip_timezones(fetch_df(query))
            counts[sheet] = len(df)
            df.to_excel(writer, sheet_name=sheet, index=False)

            ws = writer.sheets[sheet]
            ws.freeze_panes = "A2"
            if df.columns.size:
                ws.auto_filter.ref = ws.dimensions
            for idx, col in enumerate(df.columns, start=1):
                longest = max([len(str(col))] + [len(str(v)) for v in df[col].head(500)])
                ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(longest + 2, 60)
    return buf.getvalue(), counts


def page_export_excel() -> None:
    st.title("Export to Excel")
    st.caption(
        "Downloads the whole inventory as one Excel file: items, projects, locations, "
        "categories, users and the import log, each on its own sheet. "
        "Login accounts are not included."
    )

    if st.button("Prepare export", type="primary"):
        with st.spinner("Reading the database..."):
            data, counts = build_workbook()
        st.session_state["_export_xlsx"] = data
        st.session_state["_export_counts"] = counts
        st.session_state["_export_time"] = datetime.now()

    data = st.session_state.get("_export_xlsx")
    if not data:
        return

    counts = st.session_state["_export_counts"]
    stamp = st.session_state["_export_time"]
    st.success(
        f"Export ready ({stamp.strftime('%Y-%m-%d %H:%M')}): "
        + ", ".join(f"{n} {sheet.lower()}" for sheet, n in counts.items())
    )
    st.download_button(
        "Download Excel file",
        data=data,
        file_name=f"lab_inventory_{stamp.strftime('%Y-%m-%d_%H%M')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
