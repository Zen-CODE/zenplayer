"""
zenmpris.py — MPRIS2 D-Bus server for ZenPlayer
=================================================
Publishes ZenPlayer on the D-Bus session bus as
``org.mpris.MediaPlayer2.zenplayer`` so that desktop environments (GNOME
Shell, KDE Plasma, Waybar, …) and tools such as ``playerctl`` can control
playback and display track metadata / album art natively.

Requires (system):
    python3-dbus, python3-gi / PyGObject

Requires (pip):
    mpris_server~=0.9
"""

from __future__ import annotations

import logging
from pathlib import Path
from threading import Thread
from typing import Optional

from mpris_server.adapters import MprisAdapter, PlayState, LoopStatus, Track
from mpris_server.mpris.metadata import MetadataObj
from mpris_server.server import EventAdapter, Server

from zenmpd import ZenMPD
from mpd import MPDClient  # local import keeps top-level clean


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_COVER_CACHE = Path("/tmp/zenplayer_cover.jpg")


def _art_uri(albumart) -> Optional[str]:
    """
    Return a ``file://`` URI for the album artwork, or *None*.

    ``ZenMPD.nowplaying()`` returns *albumart* as one of:

    * ``bytes`` – embedded art retrieved via MPD's ``albumart`` command
    * ``str``   – absolute path to a folder image found by
                  ``ZenMPD._get_folder_art()``
    * ``None``  – no art available
    """
    if isinstance(albumart, str) and Path(albumart).exists():
        return Path(albumart).as_uri()

    if isinstance(albumart, (bytes, bytearray)) and albumart:
        _COVER_CACHE.write_bytes(albumart)
        return _COVER_CACHE.as_uri()

    return None


def _mpd_state_to_playstate(mpd_state: str) -> PlayState:
    return {
        "play": PlayState.PLAYING,
        "pause": PlayState.PAUSED,
        "stop": PlayState.STOPPED,
    }.get(mpd_state, PlayState.STOPPED)


def _us(seconds: float) -> int:
    """Convert *seconds* (float) → MPRIS microseconds (int)."""
    return int(seconds * 1_000_000)


def _get_mpd_info() -> tuple[dict, dict, object]:
    """
    Return ``(status, song, albumart)`` from MPD, or three empty values on error.
    """
    try:
        return ZenMPD.nowplaying()
    except Exception:
        return {}, {}, None


def _build_metadata_obj(status: dict, song: dict, albumart) -> MetadataObj:
    """
    Build a :class:`MetadataObj` from MPD status/song dicts.
    This is what ``MprisAdapter.metadata()`` must return.
    """
    file_path = song.get("file", "")
    parts = file_path.split("/")

    song_id = song.get("id", "0")
    track_id = f"/org/mpris/MediaPlayer2/Track/{song_id}"
    duration = _us(float(status.get("duration", 0.0)))

    name = song.get("title") or (parts[-1] if parts else "Unknown")
    artist = song.get("artist") or (parts[-3] if len(parts) >= 3 else "Unknown")
    album = song.get("album") or (parts[-2] if len(parts) >= 2 else "Unknown")

    raw_track = str(song.get("track", "0")).split("/")[0]
    track_number = int(raw_track) if raw_track.isdigit() else None

    art = _art_uri(albumart)

    return MetadataObj(
        track_id=track_id,
        title=name,
        artists=[artist],
        album=album,
        length=duration,
        track_number=track_number,
        art_url=art,
    )


def _build_track(status: dict, song: dict, albumart) -> Track:
    """
    Build a lightweight :class:`Track` (used by ``get_current_track`` etc.).
    """
    file_path = song.get("file", "")
    parts = file_path.split("/")

    song_id = song.get("id", "0")
    track_id = f"/org/mpris/MediaPlayer2/Track/{song_id}"
    duration = _us(float(status.get("duration", 0.0)))

    name = song.get("title") or (parts[-1] if parts else "Unknown")
    artist = song.get("artist") or (parts[-3] if len(parts) >= 3 else "Unknown")
    album = song.get("album") or (parts[-2] if len(parts) >= 2 else "Unknown")

    raw_track = str(song.get("track", "0")).split("/")[0]
    track_number = int(raw_track) if raw_track.isdigit() else None

    art = _art_uri(albumart)

    return Track(
        track_id=track_id,
        name=name,
        album=album,
        artists=(artist,),
        length=duration,
        track_number=track_number,
        art_url=art or "",
    )


# ---------------------------------------------------------------------------
# MPRIS Adapter  (D-Bus calls → ZenMPD)
# ---------------------------------------------------------------------------


class ZenMprisAdapter(MprisAdapter):
    """
    Maps every MPRIS2 D-Bus method / property call to the corresponding
    ``ZenMPD`` static method.

    ``MprisAdapter`` combines ``RootAdapter`` and ``PlayerAdapter`` in a
    single class; we only override what ZenPlayer actually supports.
    """

    # ── Root interface ───────────────────────────────────────────────────────

    def can_quit(self) -> bool:
        return False

    def can_raise(self) -> bool:
        return False

    def can_fullscreen(self) -> bool:
        return False

    def has_tracklist(self) -> bool:
        return False

    def get_desktop_entry(self) -> str:
        return "zenplayer"

    def get_uri_schemes(self) -> list[str]:
        return ["file"]

    def get_mime_types(self) -> list[str]:
        return [
            "audio/mpeg",
            "audio/flac",
            "audio/ogg",
            "audio/mp4",
            "audio/x-m4a",
            "audio/wav",
        ]

    # ── Player interface — control ────────────────────────────────────────────

    def can_control(self) -> bool:
        return True

    def can_play(self) -> bool:
        return True

    def can_pause(self) -> bool:
        return True

    def can_seek(self) -> bool:
        return True

    def can_go_next(self) -> bool:
        try:
            status = ZenMPD.status()
            pos = int(status.get("song", -1))
            length = int(status.get("playlistlength", 0))
            return pos + 1 < length
        except Exception:
            return False

    def can_go_previous(self) -> bool:
        try:
            return int(ZenMPD.status().get("song", 0)) > 0
        except Exception:
            return False

    def play(self):
        ZenMPD.play()

    def pause(self):
        ZenMPD.pause()

    def resume(self):
        ZenMPD.play()

    def stop(self):
        ZenMPD.stop()

    def next(self):
        ZenMPD.next()

    def previous(self):
        ZenMPD.previous()

    def seek(self, time: int, track_id=None):
        """Seek *time* microseconds relative to the current position."""
        try:
            status = ZenMPD.status()
            elapsed = float(status.get("elapsed", 0.0))
            new_pos = max(0.0, elapsed + time / 1_000_000)
            ZenMPD._ensure_client().seekcur(new_pos)
        except Exception as e:
            logging.warning("ZenMpris: seek failed: %s", e)

    def open_uri(self, uri: str):
        pass  # not supported

    # ── Player interface — state ──────────────────────────────────────────────

    def get_playstate(self) -> PlayState:
        try:
            status = ZenMPD.status()
            return _mpd_state_to_playstate(status.get("state", "stop"))
        except Exception:
            return PlayState.STOPPED

    def get_rate(self) -> float:
        return 1.0

    def set_rate(self, value: float):
        pass  # MPD does not support variable playback rate

    def get_minimum_rate(self) -> float:
        return 1.0

    def get_maximum_rate(self) -> float:
        return 1.0

    def set_minimum_rate(self, value: float):
        pass

    def set_maximum_rate(self, value: float):
        pass

    def get_shuffle(self) -> bool:
        try:
            return ZenMPD.status().get("random", "0") == "1"
        except Exception:
            return False

    def set_shuffle(self, value: bool):
        try:
            ZenMPD._ensure_client().random(1 if value else 0)
        except Exception as e:
            logging.warning("ZenMpris: set_shuffle failed: %s", e)

    def is_repeating(self) -> bool:
        try:
            return ZenMPD.status().get("repeat", "0") == "1"
        except Exception:
            return False

    def set_repeating(self, value: bool):
        try:
            ZenMPD._ensure_client().repeat(1 if value else 0)
        except Exception as e:
            logging.warning("ZenMpris: set_repeating failed: %s", e)

    def set_loop_status(self, value: LoopStatus):
        try:
            client = ZenMPD._ensure_client()
            if value == LoopStatus.NONE:
                client.repeat(0)
                client.single(0)
            elif value == LoopStatus.PLAYLIST:
                client.repeat(1)
                client.single(0)
            elif value == LoopStatus.TRACK:
                client.repeat(1)
                client.single(1)
        except Exception as e:
            logging.warning("ZenMpris: set_loop_status failed: %s", e)

    def is_playlist(self) -> bool:
        return False

    def is_mute(self) -> bool:
        return False

    def set_mute(self, value: bool):
        pass

    def get_volume(self) -> float:
        try:
            vol = ZenMPD.status().get("volume", "0")
            return int(vol) / 100.0 if vol != "-1" else 0.0
        except Exception:
            return 0.0

    def set_volume(self, value: float):
        try:
            ZenMPD._ensure_client().setvol(int(max(0.0, min(1.0, value)) * 100))
        except Exception as e:
            logging.warning("ZenMpris: set_volume failed: %s", e)

    def get_current_position(self) -> int:
        """Return current track position in MPRIS microseconds."""
        try:
            return _us(float(ZenMPD.status().get("elapsed", 0.0)))

        except Exception as e:
            logging.error("get_current_position error! %s", e)
            return 0

    # ── Metadata ──────────────────────────────────────────────────────────────

    def get_current_track(self) -> Track:
        status, song, albumart = _get_mpd_info()
        if not song:
            return Track()
        return _build_track(status, song, albumart)

    def get_next_track(self) -> Track:
        return Track()

    def get_previous_track(self) -> Track:
        return Track()

    def get_art_url(self, track) -> str:
        _status, _song, albumart = _get_mpd_info()
        return _art_uri(albumart) or ""

    def get_stream_title(self) -> str:
        return ""

    def metadata(self) -> MetadataObj:
        """
        Called by the D-Bus player interface to populate ``Metadata``.
        Must return a :class:`MetadataObj` (or dict keyed by MPRIS entry strings).
        """
        status, song, albumart = _get_mpd_info()
        if not song:
            return MetadataObj()
        return _build_metadata_obj(status, song, albumart)


# ---------------------------------------------------------------------------
# MPD Idle Watcher  (dedicated thread)
# ---------------------------------------------------------------------------


class MpdIdleWatcher(Thread):
    """
    Blocks on MPD's ``idle`` command on a **dedicated** connection so that
    it never interferes with the shared ``ZenMPD`` client used by the rest
    of the app.

    When MPD reports a subsystem change the watcher fires the appropriate
    :class:`EventAdapter` callback, which in turn emits a D-Bus
    ``PropertiesChanged`` signal.
    """

    def __init__(self, events: EventAdapter):
        super().__init__(daemon=True, name="mpd-idle-watcher")
        self.events = events
        self._stop_flag = False

    def run(self):
        client = MPDClient()
        try:
            client.connect("127.0.0.1", 6600)
            logging.info("MpdIdleWatcher: connected to MPD")
        except Exception as e:
            logging.error("MpdIdleWatcher: cannot connect to MPD: %s", e)
            return

        while not self._stop_flag:
            try:
                # Blocks until MPD reports a change in the listed subsystems
                changed = client.idle("player", "mixer", "playlist", "options")
                self._dispatch(changed)
            except Exception as e:
                if self._stop_flag:
                    break
                logging.warning("MpdIdleWatcher: idle error (%s), reconnecting…", e)
                try:
                    client.connect("127.0.0.1", 6600)
                except Exception as reconnect_err:
                    logging.error("MpdIdleWatcher: reconnect failed: %s", reconnect_err)
                    break

        try:
            client.disconnect()
        except Exception:
            pass
        logging.info("MpdIdleWatcher: stopped")

    def _dispatch(self, changed: list[str]):
        """Translate MPD subsystem names → EventAdapter notifications."""
        if "player" in changed:
            # Song or playback state changed — push both
            self.events.on_playback()
            self.events.on_title()
        if "mixer" in changed:
            self.events.on_volume()
        if "options" in changed:
            # random / repeat / single flags changed
            self.events.on_options()
        if "playlist" in changed:
            # Queue contents changed
            self.events.on_title()

    def stop(self):
        self._stop_flag = True


# ---------------------------------------------------------------------------
# Public controller
# ---------------------------------------------------------------------------


class ZenMpris:
    """
    Thin controller that mirrors the ``WebServer`` class in ``webserver.py``.

    Call ``ZenMpris.start()`` from ``main.py`` after the ``Controller`` has
    been built.  The GLib main loop runs on a daemon thread so it does not
    block the Kivy event loop.
    """

    _server: Optional[Server] = None
    _watcher: Optional[MpdIdleWatcher] = None
    _thread: Optional[Thread] = None

    @staticmethod
    def start():
        """Start the MPRIS2 server and MPD idle watcher on background threads."""
        adapter = ZenMprisAdapter()

        # Build the Server first so it creates the Root/Player interface objects,
        # then construct EventAdapter with those interfaces and wire it back.
        server = Server("zenplayer", adapter=adapter)
        events = EventAdapter(
            root=server.root,
            player=server.player,
            playlists=server.playlists,
            tracklist=server.tracklist,
        )
        server.set_event_adapter(events)
        server.publish()

        watcher = MpdIdleWatcher(events)
        # watcher.start()

        glib_thread = Thread(target=server.loop, daemon=True, name="mpris2-glib")
        glib_thread.start()

        ZenMpris._server = server
        ZenMpris._watcher = watcher
        ZenMpris._thread = glib_thread

        logging.info(
            "ZenMpris: MPRIS2 server running as org.mpris.MediaPlayer2.zenplayer"
        )

    @staticmethod
    def stop():
        """Signal the idle watcher to exit (GLib loop stops with the process)."""
        if ZenMpris._watcher:
            ZenMpris._watcher.stop()
        logging.info("ZenMpris: stopped")
