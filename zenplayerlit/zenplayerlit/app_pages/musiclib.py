from datetime import datetime
from os import sep
from os import stat as os_stat
from typing import Any, Dict, List

import pandas as pd
import streamlit as st
from pydantic import BaseModel, model_validator

from library.library import Library
from library.filesystemextractor import FileSystemExtractor as FSE
from styler import Styler
from mutagen.easyid3 import EasyID3


def has_id3_data(file_name: str) -> bool:
    try:
        audio: dict = EasyID3(file_name)
        return bool(audio)
    except Exception:
        return False


class LibraryFile(BaseModel):
    # Required
    artist: str
    album: str
    file_path: str
    file_ext: str

    # Calculated
    file_size: float | None
    """File size in MB"""

    modified: datetime | None
    """Last modified date (the created date is unreliable)"""

    accessed: datetime | None

    @model_validator(mode="before")
    @classmethod
    def add_fields(cls, data: Any) -> Any:
        # Check if the input is a dictionary or map-like
        if isinstance(data, dict):
            stat_info = os_stat(data["file_path"])
            data["modified"] = datetime.fromtimestamp(stat_info.st_mtime)
            data["accessed"] = datetime.fromtimestamp(stat_info.st_atime)
            data["file_size"] = stat_info.st_size / (1024 * 1024)

        return data

    def get_display(self) -> Dict:
        return {
            "Artist": self.artist,
            "Album": self.album,
            "File name": self.file_path.split(sep)[-1],
            "File type": self.file_path.split(".")[-1].lower(),
            "Modified": self.modified.strftime("%Y-%m-%d %H:%M:%S"),
            "Accessed": self.accessed.strftime("%Y-%m-%d %H:%M:%S"),
            "File size": f"{self.file_size:.2f} MB",
        }


class LibAnalysis:
    def __init__(self):
        self.library = library = Library({})

        self.file_list = file_list = []
        for i, artist in enumerate(library.get_artists()):
            for k, album in enumerate(library.get_albums(artist)):
                album_path = library.get_path(artist, album)
                for j, track in enumerate(library.get_tracks(artist, album)):
                    file_list.append(
                        LibraryFile(
                            artist=artist,
                            album=album,
                            file_path=sep.join([album_path, track]),
                            file_ext=track.split(".")[-1],
                        )
                    )
                if cover := library.get_cover_path(artist, album):
                    file_list.append(
                        LibraryFile(
                            artist=artist,
                            album=album,
                            file_path=cover,
                            file_ext=cover.split(".")[-1],
                        )
                    )

    def get_metadata(self) -> dict:
        """Return a dictionary of metadata on the library.

        Sample:
        ```json
        {
            "Artists": 100,
            "Albums": 100,
            "Tracks": 100,
            "Covers": 100
        }
        ```
        """
        artists, albums, tracks, covers = 0, 0, 0, 0
        library = self.library
        for artist in library.get_artists():
            artists += 1
            for album in library.get_albums(artist):
                albums += 1
                tracks += len(library.get_tracks(artist, album))
                if "default.png" not in library.get_cover_path(artist, album):
                    covers += 1

        return {
            "Path": library.path,
            "Artists": artists,
            "Albums": albums,
            "Tracks": tracks,
            "Covers": covers,
        }

    def get_file_data(self) -> List[LibraryFile]:
        return self.file_list


def show_musiclib():
    Styler.add_header("Music Library Info", "images/zencode.jpg")

    with st.spinner("Loading Library..."):
        analysis = LibAnalysis()

        st.subheader("Library Metadata")
        data = {name: value for name, value in analysis.get_metadata().items()}
        st.table(data)

        st.subheader("File Statistics")
        df = pd.DataFrame(
            [lib_file.get_display() for lib_file in analysis.get_file_data()]
        )
        st.data_editor(df)

        show_tags = st.checkbox("Missing ID3 Tags")
        if show_tags:
            st.markdown("**Files Missing ID3 Tags**")
            for lib_file in analysis.get_file_data():
                if (
                    not has_id3_data(lib_file.file_path)
                    and lib_file.file_ext in FSE.music_types
                ):
                    st.markdown(f"Missing tags: {lib_file.file_path}")
            st.markdown("**Done**")
