from functools import lru_cache
from uuid import uuid4

import requests
import streamlit as st
from mutagen.easyid3 import EasyID3

from styler import Styler
from zencore import ZENPLAYER_URL


class ZenPlayer:
    def __init__(self):
        self.data = {}

    @staticmethod
    def _button(name=None):
        if name:
            requests.get(f"{ZENPLAYER_URL}/zenplayer/{name}")

    def show_control_buttons(self):
        """Adds a row of control buttons to the Streamlit app."""
        prev_, stop_, play_pause_, next_, vol_down_, vol_up_, refresh_ = st.columns(
            spec=[1, 1, 2, 1, 1, 1, 1], border=False
        )
        prev_.button(
            "⏮️",
            on_click=self._button,
            args=("play_previous",),
            width="stretch",
        )
        stop_.button(
            "⏹️",
            on_click=self._button,
            args=("stop",),
            width="stretch",
        )
        play_pause_.button(
            "▶️" if self.data.get("state") != "Playing" else "⏸",
            on_click=self._button,
            args=("play_pause",),
            width="stretch",
        )
        next_.button(
            "⏭️",
            on_click=self._button,
            args=("play_next",),
            width="stretch",
        )
        vol_down_.button(
            "🔉",
            on_click=self._button,
            args=("volume_down",),
            width="stretch",
        )
        vol_up_.button(
            "🔊",
            on_click=self._button,
            args=("volume_up",),
            width="stretch",
        )
        refresh_.button(
            "⟳",
            on_click=self._button,
            width="stretch",
        )

    def show_playing_info(self):
        def get_time(time_s):
            return (
                str(int(time_s / 60)).zfill(2)
                + "m "
                + str(int(time_s % 60)).zfill(2)
                + "s"
            )

        data = self.data
        meta = requests.get(f"{ZENPLAYER_URL}/zenplayer/get_track_meta").json()
        st.table(
            {
                ":material/artist: Artist": f":blue[{data['artist']}]",
                ":material/album: Album": f":green[{data['album']}]",
                ":material/music_note: Track": f":yellow[{data['file_name'].split('/')[-1].split('.')[0]}]",
                ":material/graphic_eq: Format": f"{meta['sample_rate']}hz, {meta['bitrate']}kbps, "
                f"{get_time(meta['length'])}",
            },
            border="horizontal",
            width="content",
        )
        st.write()

    def show_progress_bar(self):
        col1, col2 = st.columns([0.1, 0.9])
        col1.write("📍")
        col2.progress(self.data["position"], text=None, width="stretch")
        col1.write("🔈")
        col2.progress(self.data["volume"], text=None, width="stretch")

    @staticmethod
    @lru_cache
    def _get_id3_data(file_name: str) -> dict:
        try:
            audio = EasyID3(file_name)
            data = {key.title(): value[0] for key, value in audio.items()}
            return data
        except Exception:
            return {"-": "-"}

    def show_id3_tag(self):
        file_name = self.data["file_name"]
        if file_name.split(".")[-1].lower() == "mp3":
            data = self._get_id3_data(file_name)
            st.markdown("**ID3 Tag Data**")
            labelled = {"Property": [], "Value": []}
            for k, v in data.items():
                labelled["Property"].append(k)
                labelled["Value"].append(v)

            st.dataframe(labelled)
        else:
            st.write("No ID3 tag available for non-mp3 files")

    def show_playlist(self):
        data = requests.get(f"{ZENPLAYER_URL}/zenplaylist/get_playlist").json()
        active_file = self.data.get("file_name")
        st.subheader("Playlist")
        st.divider()
        for item in data:
            if active_file and item.get("filename") == active_file:
                st.info(f"🟢 **{item['text']}**")
            else:
                st.write(item["text"])

    @st.fragment(run_every=5)
    def show_fragment(self):
        try:
            self.data = requests.get(f"{ZENPLAYER_URL}/zenplayer/get_state").json()
        except Exception as e:
            st.warning(f"Failed for get ZenPlayer state: {e}")
            return

        col1, col2 = st.columns(2)
        with col1:
            st.image(f"{ZENPLAYER_URL}/zenplayer/get_track_cover?random={uuid4()}")
        with col2:
            self.show_playing_info()
            self.show_id3_tag()
            self.show_progress_bar()
            self.show_control_buttons()

        self.show_playlist()

    def show(self):
        Styler.add_header("ZenPlayer", "images/zencode.jpg")
        st.divider()
        self.show_fragment()


def show_zenplayer():
    ZenPlayer().show()
