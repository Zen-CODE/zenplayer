import streamlit as st
import httpx
from styler import Styler
import pandas as pd
from os import environ


class BOINC:
    @staticmethod
    def get_wcg_stats():
        """Show World COmpute Grid stats"""
        verification_code = environ["BOINC_VERIFICATION_CODE"]
        member_name = environ["BOINC_MEMBER_NAME"]
        url = (
            f"https://www.worldcommunitygrid.org/api/members/{member_name}"
            f"/results?code={verification_code}"
        )
        return httpx.get(url).json()


def show_boinc_stats():
    """Show BOINC stas usage."""
    stats: dict = BOINC.get_wcg_stats()
    results: list = stats["ResultsStatus"].pop("Results")

    Styler.add_header("BOINC Stats", "images/boinc_logo.png")

    stats_df: pd.DataFrame = pd.DataFrame(stats)
    st.dataframe(stats_df)

    results_df: pd.DataFrame = pd.DataFrame(results)
    st.dataframe(results_df)
