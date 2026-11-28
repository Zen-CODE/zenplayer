"""
ZenPlayer
=========

ZenPlayer is a minimal audio/video player that explores the ability of the
Kivy framework.

"""

from kivy.app import App
from kivy.logger import Logger, LOG_LEVELS
from kivy.utils import platform

from components.config import Config
from components.controller import Controller
from webserver.webserver import WebServer
from zenmpris import ZenMpris
import logging


class ZenPlayer(App):
    """
    The App initialisation class
    """

    ctrl: Controller | None = None
    """ Reference to the instantiated Controller class. """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if platform == "android":
            Logger.info(f"ZenPlayer: Settings datadir to {self.user_data_dir}")
            Config.set_config_folder(self.user_data_dir)
        self._config = Config.load("zenplayer.json")
        self.init_logging()

    def init_logging(self):
        [
            logging.getLogger(name).setLevel(logging.WARNING)
            for name in logging.root.manager.loggerDict
        ]
        Logger.setLevel(LOG_LEVELS[self._config["log_level"]])

    def on_pause(self):
        """Enable support for pause"""
        return True

    def on_resume(self):
        """Enable support for resume"""

    def build(self):
        """Build the app and return the screen manager"""
        self.ctrl = Controller(app=self, config=self._config)
        if self._config["enable_webserver"]:
            WebServer.start(self.ctrl)
        else:
            Logger.info("ZenPlayer: Disabling WebServer")

        if self._config.get("enable_mpris", True):
            ZenMpris.start()
        else:
            Logger.info("ZenPlayer: MPRIS2 server disabled")

        return self.ctrl.zenplayer

    def on_stop(self):
        """The app is closing. Save the state."""
        self.ctrl.save()
        ZenMpris.stop()


ZenPlayer().run()
