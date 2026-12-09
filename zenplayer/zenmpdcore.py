from mpd import MPDClient
from contextlib import contextmanager
from collections.abc import Generator


@contextmanager
def get_mpd_client() -> Generator[MPDClient]:
    """Return an MPDClient and close immediately thereafter."""

    client = MPDClient()
    client.connect("127.0.0.1", 6600)

    # Ensure no randomisation or repeats
    # client.random(0)
    # client.repeat(0)
    # client.single(0)  # optional: prevents single-track repeat/stop-after-track
    try:
        yield client
    finally:
        client.disconnect()


class MPDCore:
    @staticmethod
    def pause():
        with get_mpd_client() as client:
            client.pause(1)

    @staticmethod
    def stop():
        with get_mpd_client() as client:
            client.stop()

    @staticmethod
    def stats() -> dict:
        with get_mpd_client() as client:
            return client.stats()

    @staticmethod
    def outputs() -> dict:
        with get_mpd_client() as client:
            return client.outputs()

    @staticmethod
    def listmounts() -> list[str]:
        with get_mpd_client() as client:
            mounts = client.listmounts()
            return [mount for mount in mounts]

    @staticmethod
    def status() -> dict:
        with get_mpd_client() as client:
            return client.status()

    @staticmethod
    def currentsong() -> dict:
        with get_mpd_client() as client:
            return client.currentsong()

    @staticmethod
    def addid(file_name: str, index: int) -> int:
        with get_mpd_client() as client:
            return client.addid(file_name, index)

    @staticmethod
    def update() -> None:
        with get_mpd_client() as client:
            return client.update()
