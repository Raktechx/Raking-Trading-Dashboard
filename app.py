"""Streamlit entry point for the snapshot-backed public dashboard."""
from __future__ import annotations

import streamlit as st
from streamlit_autorefresh import st_autorefresh

from raking.dashboard_streamlit import render

st.set_page_config(
    page_title="Raking Trader Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st_autorefresh(interval=60_000, key="snapshot-refresh")
render()
