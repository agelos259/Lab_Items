from datetime import date
import streamlit as st
from config import CONDITIONS
from queries import fetch_lookup, fetch_subcategories, fetch_df
from inventory import update_items


def item_form(ids, key, row=None):
    """One explicit form for full, quick and bulk editing. Bulk fields opt in."""
    bulk = row is None
    row = row or {}
    changes = {}
    st.caption(f'Editing {len(ids)} item(s). Only enabled fields will change.' if bulk else f'Editing {ids[0]}')
    selected_fields = set()
    if bulk:
        st.markdown('**Choose fields to change**')
        labels = {'item_name':'Item Name','category_id':'Category','subcategory_id':'Subcategory','condition':'Condition','location_id':'Location','project_id':'Project','user_id':'Assigned To','unit_price_ex_vat':'Unit Price ex VAT','unit_price_inc_vat':'Unit Price inc VAT','total_price_ex_vat':'Total Price ex VAT','total_price_inc_vat':'Total Price inc VAT'}
        columns = st.columns(3)
        for i, (field, label) in enumerate(labels.items()):
            if columns[i % 3].checkbox(label, key=key+'_enable_'+field):
                selected_fields.add(field)
    cat_active=not bulk or 'category_id' in selected_fields
    sub_active=not bulk or 'subcategory_id' in selected_fields
    cats=fetch_lookup('categories','category_id','category_name')
    parent=row.get('category_id')
    if cat_active:
        choices=([None] if not bulk and parent is None else [])+list(cats)
        if not choices:
            st.warning('Add a Category first.')
            return None
        parent=st.selectbox('Category',choices,index=choices.index(parent) if parent in choices else 0,
            format_func=lambda i:cats.get(i,'— None —'),key=key+'_category_choice')
        # An unchanged nullable category is allowed for legacy imports.
        if parent is not None:
            changes['category_id']=parent
    elif sub_active:
        marks=','.join('?' for _ in ids)
        parents=fetch_df(f'SELECT DISTINCT category_id FROM items WHERE internal_id IN ({marks}) AND deleted_at IS NULL',tuple(ids))
        if len(parents)!=1 or parents['category_id'].isna().any():
            st.warning('For mixed categories, enable Category and Subcategory together.')
            return None
        parent=int(parents.iloc[0]['category_id'])
    subs=fetch_subcategories(parent) if sub_active else {}
    if bulk and cat_active and not sub_active:
        st.caption('Changing category clears a subcategory that belongs to the old category.')
    with st.form(key):
        def enabled(field, label):
            return not bulk or field in selected_fields
        def text(field, label, required=False):
            active = enabled(field, label)
            value = st.text_input(label, value=row.get(field) or '', key=key+'_'+field, disabled=not active)
            if active:
                changes[field] = value.strip() if required else value.strip() or None
        def lookup(field, label, table, id_col, name_col, nullable=False):
            options = fetch_lookup(table, id_col, name_col)
            ids_ = ([None] if nullable else []) + list(options)
            if not ids_:
                st.warning('Add a '+label+' first.')
                return
            active = enabled(field, label)
            current = row.get(field)
            value = st.selectbox(label, ids_, index=ids_.index(current) if current in ids_ else 0, format_func=lambda i: options.get(i, '— None —'), key=key+'_'+field, disabled=not active)
            if active:
                changes[field] = value
        text('item_name', 'Item Name', True)
        if sub_active:
            sub_options=[None]+list(subs)
            current=row.get('subcategory_id')
            sid=st.selectbox('Subcategory',sub_options,index=sub_options.index(current) if current in sub_options else 0,
                format_func=lambda i:subs.get(i,'— None —'),key=key+'_subcategory_'+str(parent))
            changes['subcategory_id']=sid
        active = enabled('condition', 'Condition')
        value = st.selectbox('Condition', CONDITIONS, index=CONDITIONS.index(row['condition']) if row.get('condition') in CONDITIONS else 0, disabled=not active)
        if active:
            changes['condition'] = value
        lookup('location_id','Location','locations','location_id','location_name')
        lookup('project_id','Project','projects','project_id','project_name',True)
        lookup('user_id','Assigned To','users','user_id','name',True)
        with st.expander('Περισσότερα'):
            if not bulk:
                text('model', 'Model')
                text('manufacturer_sn', 'Serial Number / S/N')
                changes['quantity'] = st.number_input('Quantity', min_value=1, value=int(row.get('quantity') or 1))
                changes['received'] = st.selectbox('Received', [None,'ΝΑΙ','ΟΧΙ'], index=[None,'ΝΑΙ','ΟΧΙ'].index(row.get('received')) if row.get('received') in [None,'ΝΑΙ','ΟΧΙ'] else 0, format_func=lambda x:x or '—')
                current = row.get('expected_return_date')
                changes['expected_return_date'] = st.date_input('Expected Return Date', value=date.fromisoformat(current) if current else None)
                if changes['expected_return_date']:
                    changes['expected_return_date'] = changes['expected_return_date'].isoformat()
            for field,label in [('unit_price_ex_vat','Unit Price ex VAT'),('unit_price_inc_vat','Unit Price inc VAT'),('total_price_ex_vat','Total Price ex VAT'),('total_price_inc_vat','Total Price inc VAT')]:
                active = enabled(field,label)
                value = st.number_input(label, min_value=0.0, value=float(row[field]) if row.get(field) is not None else None, step=.01, disabled=not active, key=key+'_'+field)
                if active:
                    changes[field] = value
        save = st.form_submit_button('Αποθήκευση', type='primary')
        cancel = st.form_submit_button('Ακύρωση')
    if cancel:
        return 'cancel'
    if save:
        try:
            update_items(ids, changes)
        except Exception as e:
            st.error(str(e))
        else:
            st.success(f'Saved {len(ids)} item(s).')
            return 'saved'
    return None
