"""Accessible blue/white application theme and shared table presentation."""
import streamlit as st

STATUS_COLORS = {
    'Available': ('#DCFCE7', '#166534'),
    'In Use': ('#DBEAFE', '#1E40AF'),
    'Needs Repair': ('#FFEDD5', '#9A3412'),
    'Broken': ('#FEE2E2', '#991B1B'),
}


def style_frame(df):
    """Style readonly status cells while retaining their text and raw values."""
    styled = df.style
    if 'Condition' in df:
        def status(value):
            bg, fg = STATUS_COLORS.get(value, ('#FFFFFF', '#001A4B'))
            return f'background-color: {bg}; color: {fg}; font-weight: bold'
        styled = styled.map(status, subset=['Condition'])
    return styled


def danger_button(label, key, **kwargs):
    with st.container(key='danger_'+key):
        return st.button(label, key=key, type='primary', **kwargs)


def apply_styles():
    st.markdown('''<style>
    html, body, .stApp {font-family: Arial, sans-serif; color:#102A43; background:#fff; color-scheme:light;}
    [data-testid="stHeader"] {background:#fff;}
    h1 {font-size:2rem !important; color:#001A4B; border-bottom:2px solid #6EC1E4; padding-bottom:.4rem;}
    h2 {font-size:1.5rem !important;}
    h3 {font-size:1.15rem !important;}
    p, li, label, input, textarea, [role="combobox"], [data-baseweb="select"] {font-size:16px !important; line-height:1.5;}
    [data-testid="stWidgetLabel"] p {font-size:16px !important; font-weight:600; color:#102A43 !important;}
    [data-testid="stMain"] :is([data-testid="stRadio"], [data-testid="stCheckbox"], [data-testid="stToggle"]) label,
    [data-testid="stMain"] :is([data-testid="stRadio"], [data-testid="stCheckbox"], [data-testid="stToggle"]) label p,
    [data-testid="stMain"] :is([data-testid="stExpander"], [data-testid="stMetricLabel"], [data-testid="stMetricValue"]) p,
    [data-testid="stMain"] [role="tab"] p {color:#102A43 !important;}
    [data-testid="stCaptionContainer"] p {color:#475569 !important; -webkit-text-fill-color:#475569 !important; font-size:15px !important;}
    [data-testid="stSidebar"] {background:#001A4B;}
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] label p,
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {color:#fff !important;}
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {color:#CBD5E1 !important; -webkit-text-fill-color:#CBD5E1 !important;}
    [data-testid="stSidebar"] hr {border-color:#31527A;}
    [data-testid="stSidebar"] [data-testid="stRadio"] label {
        padding:8px 12px; border-radius:6px; border-left:4px solid transparent; width:100%; margin:2px 0;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {
        background:#244B72; border-left-color:#6EC1E4;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) p {font-weight:700;}
    [data-testid="stSidebar"] [data-testid="stRadio"] label:hover {background:#15365F;}
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] {width:100% !important;}
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] > div {width:100% !important;}
    [data-testid="stSidebar"] [data-testid="stRadioOption"] {display:flex !important; box-sizing:border-box; width:100% !important; min-width:100% !important; max-width:none !important;}
    [data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child {display:none;}
    [data-testid="stSelectbox"] input, [data-testid="stSelectbox"] button,
    [data-testid="stSelectbox"] button svg {color:#001A4B !important; -webkit-text-fill-color:#001A4B !important;}
    [data-testid="stSelectbox"] [role="group"] {background:#FFFFFF !important;}
    [role="listbox"] [role="option"] {color:#001A4B !important;}
    [data-baseweb="select"] > div, [data-baseweb="select"] input,
    [data-baseweb="select"] span, [data-baseweb="select"] svg,
    [data-testid="stSidebar"] [data-baseweb="select"] * {color:#001A4B !important; fill:#001A4B;}
    [data-baseweb="select"] > div,
    [data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="textarea"] {
        background:#FFFFFF !important; color:#102A43 !important;
    }
    input:not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="file"]),
    textarea, [role="combobox"] {
        background:#FFFFFF !important; color:#102A43 !important;
        -webkit-text-fill-color:#102A43 !important; caret-color:#102A43 !important;
    }
    input::placeholder, textarea::placeholder {
        color:#475569 !important; -webkit-text-fill-color:#475569 !important; opacity:1;
    }
    input:-webkit-autofill, input:-webkit-autofill:focus {
        -webkit-box-shadow:0 0 0 1000px #FFFFFF inset !important;
        -webkit-text-fill-color:#102A43 !important; caret-color:#102A43 !important;
    }
    [data-baseweb="input"] button, [data-baseweb="input"] button svg,
    [data-baseweb="base-input"] button, [data-baseweb="base-input"] button svg {
        color:#102A43 !important; background:#FFFFFF !important; fill:#102A43;
    }
    [data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="textarea"] {
        border-color:#94A3B8 !important;
    }
    [data-baseweb="popover"], [role="listbox"] {background:#FFFFFF !important;}
    [data-baseweb="popover"] *, [role="listbox"] * {color:#001A4B !important;}
    [data-baseweb="tag"] {background:#DBEAFE !important; color:#001A4B !important;}
    button {font-size:16px !important; border-radius:6px !important; min-height:42px;}
    button[kind="primary"], button[kind="primaryFormSubmit"],
    [data-testid="baseButton-primary"], [data-testid="baseButton-primaryFormSubmit"] {
        background:#1765A3 !important; color:white !important; border-color:#1765A3 !important;
    }
    :is(button[kind="primary"], button[kind="primaryFormSubmit"],
    [data-testid="baseButton-primary"], [data-testid="baseButton-primaryFormSubmit"]) p {color:#FFFFFF !important;}
    button[kind="secondary"], button[kind="secondaryFormSubmit"] {
        background:#F8FAFC !important; color:#334155 !important; border-color:#CBD5E1 !important;
    }
    [class*="st-key-danger_"] button {background:#B91C1C !important; border-color:#B91C1C !important; color:white !important;}
    [class*="st-key-danger_"] button p {color:#FFFFFF !important;}
    button:disabled {opacity:.5; cursor:not-allowed;}
    button:focus-visible, input:focus-visible {outline:3px solid #6EC1E4 !important; outline-offset:2px;}
    [data-testid="stMetric"] {background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:20px;}
    [data-testid="stAlert"] p, [data-testid="stAlert"] li {
        font-size:16px !important; color:#172B4D !important; -webkit-text-fill-color:#172B4D !important;
    }
    [data-testid="stAlert"] a {color:#134B80 !important; text-decoration:underline;}
    [data-testid="stForm"] {border-radius:8px;}
    </style>''', unsafe_allow_html=True)
