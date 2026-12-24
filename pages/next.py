"""Phone-first presentation for the Streamlit staging route."""
import streamlit as st
from raking.desk_preview import render_preview

from raking.next_streamlit import main as standard_view

st.set_page_config(page_title="Raking the Trader | Preview", layout="wide",
                   initial_sidebar_state="collapsed")
try:
    document = render_preview()
except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
    st.warning("The paired preview is unavailable. Showing standard staging diagnostics.")
    standard_view()
else:
    st.html("""<style>[data-testid=stMainBlockContainer]{padding:0;max-width:none}
    [data-testid=stHeader]{display:none}
    [data-testid=stMain] iframe{height:100dvh!important;display:block}
    [data-testid=stMain]{overflow:hidden}</style>""")
    if hasattr(st, "iframe"):
        st.iframe(document, height=800, alt="Raking paper dashboard preview")
    else:
        from streamlit.components.v1 import html
        html(document, height=800, scrolling=True)
