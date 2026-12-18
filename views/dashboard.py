import math
import altair as alt
import streamlit as st
from inventory import load_items, filter_items


def count_chart(df, field):
    counts = df.groupby(field).size().reset_index(name='Count')
    maximum = int(counts['Count'].max()) if not counts.empty else 0
    step = max(1, math.ceil(maximum / 8))
    top = max(step, math.ceil(maximum / step) * step)
    return alt.Chart(counts).mark_bar(color='#1765A3').encode(
        x=alt.X(field+':N', title=None, axis=alt.Axis(labelLimit=220)),
        y=alt.Y('Count:Q', title=None,
            scale=alt.Scale(domain=[0, top], nice=False, zero=True, clamp=True),
            axis=alt.Axis(values=list(range(0, top+1, step)), format='d')),
        tooltip=[alt.Tooltip(field+':N'), alt.Tooltip('Count:Q', format='d')],
    ).properties(height=300).configure_axis(labelFontSize=15, titleFontSize=16)


def page_dashboard():
    st.title('Dashboard')
    df = filter_items(load_items(), 'dashboard', search=False)
    a,b,c = st.columns(3)
    a.metric('Total Items', len(df))
    b.metric('Available', len(df[df['Condition']=='Available']))
    c.metric('In Use', len(df[df['Condition']=='In Use']))
    if not df.empty:
        for field in ['Category', 'Location']:
            st.subheader('Items by '+field)
            st.altair_chart(count_chart(df, field), width='stretch')
