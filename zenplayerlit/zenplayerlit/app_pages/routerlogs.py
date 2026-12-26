import streamlit as st

from styler import Styler


def show_router_logs():
    """Show items of interest from the router logs."""
    Styler.add_header("Router Logs", "images/cpu.jpg")
    st.info("Router stuff here")
