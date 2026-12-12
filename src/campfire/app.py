"""App shell: single instance, tray, persistence, idle wiring (design section 9)."""
from __future__ import annotations

import getpass
import os
import signal
import sys
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import config, idle, sim
from .audio import AudioEngine
from .widget import CampfireWidget

SOUNDS_DIR = Path(__file__).resolve().parent / "assets" / "sounds"
SAVE_DEBOUNCE_MS = 500
FUEL_SAVE_MS = 60_000
_ACTIVITY = (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress,
             QEvent.Type.KeyPress, QEvent.Type.Wheel)


def instance_name() -> str:
    return os.environ.get("CAMPFIRE_INSTANCE_NAME") or f"campfire-{getpass.getuser()}"


class InstanceServer(QLocalServer):
    show_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.messages: List[bytes] = []
        self.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while self.hasPendingConnections():
            sock = self.nextPendingConnection()
            sock.setParent(self)
            sock.readyRead.connect(self._read)
            sock.disconnected.connect(self._read)  # the sender may be gone before readyRead
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                self._drain(sock)

    def _read(self) -> None:
        sock = self.sender()
        if isinstance(sock, QLocalSocket):
            self._drain(sock)

    def _drain(self, sock: QLocalSocket) -> None:
        data = bytes(sock.readAll())
        if data:
            self.messages.append(data)
            if b"show" in data:
                sock.write(b"ok")
                sock.flush()
                self.show_requested.emit()


def ensure_single_instance(name: str) -> Optional[InstanceServer]:
    """Listening server if we are first; None if another instance was told b"show"."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(200):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(200)
        # Wait for the "ok": on Windows, hanging up first can lose the message.
        sock.waitForReadyRead(1000)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    server = InstanceServer()
    if not server.listen(name):
        print(f"campfire: cannot listen on {name}: {server.errorString()}", file=sys.stderr)
    return server


class ActivityFilter(QObject):
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() in _ACTIVITY:
            idle.note_activity()
        return False


def _tray_icon() -> QIcon:
    from .scene.fire import build_sprites
    img = build_sprites()[0].scaled(32, 32, Qt.AspectRatioMode.IgnoreAspectRatio,
                                    Qt.TransformationMode.FastTransformation)
    return QIcon(QPixmap.fromImage(img))


class Shell(QObject):
    """Owns persistence, tray and shutdown for one widget."""

    def __init__(self, app: QApplication, widget: CampfireWidget, audio: AudioEngine,
                 server: Optional[InstanceServer]):
        super().__init__()
        self.app, self.widget, self.audio, self.server = app, widget, audio, server
        self.tray: Optional[QSystemTrayIcon] = None
        self.act_toggle = self.act_mute = self.act_click = None
        self._done = False
        self.filter = ActivityFilter()
        app.installEventFilter(self.filter)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(SAVE_DEBOUNCE_MS)
        self.save_timer.timeout.connect(self.save_config)
        self.fuel_timer = QTimer(self)
        self.fuel_timer.setInterval(FUEL_SAVE_MS)
        self.fuel_timer.timeout.connect(self.save_fuel)
        self.fuel_timer.start()
        widget.config_changed.connect(self._config_changed)
        widget.quit_requested.connect(self.quit)
        app.aboutToQuit.connect(self.shutdown)
        if server is not None:
            server.show_requested.connect(self.show_widget)

    # -- persistence ------------------------------------------------------
    def _config_changed(self) -> None:
        self.save_timer.start()
        self.sync_tray()

    def save_config(self) -> None:
        try:
            config.save_config(self.widget.cfg)
        except OSError as e:
            print(f"campfire: cannot save config: {e}", file=sys.stderr)

    def save_fuel(self) -> None:
        try:
            config.save_state(self.widget.state.fuel)
        except OSError as e:
            print(f"campfire: cannot save state: {e}", file=sys.stderr)

    def shutdown(self) -> None:
        if self._done:
            return
        self._done = True
        self.save_timer.stop()
        self.fuel_timer.stop()
        self.save_config()
        self.save_fuel()
        self.widget.timer.stop()
        self.audio.shutdown()
        self.app.removeEventFilter(self.filter)
        if self.tray is not None:
            self.tray.hide()
        if self.server is not None:
            self.server.close()
            QLocalServer.removeServer(self.server.fullServerName())

    def quit(self) -> None:
        self.shutdown()
        self.app.quit()

    # -- window / tray ----------------------------------------------------
    def show_widget(self) -> None:
        self.widget.show()
        self.widget.raise_()
        self.widget.activateWindow()
        self.sync_tray()

    def toggle_visible(self) -> None:
        if self.widget.isVisible():
            self.widget.hide()
        else:
            self.show_widget()
        self.sync_tray()

    def make_tray(self) -> QSystemTrayIcon:
        tray = QSystemTrayIcon(_tray_icon())
        tray.setToolTip("campfire")
        menu = QMenu()
        self.act_toggle = menu.addAction("Hide")
        self.act_toggle.triggered.connect(self.toggle_visible)
        self.act_mute = menu.addAction("Mute")
        self.act_mute.setCheckable(True)
        self.act_mute.triggered.connect(lambda _=False: self.widget.toggle_mute())
        self.act_click = menu.addAction("Click-through")
        self.act_click.setCheckable(True)
        self.act_click.triggered.connect(lambda on=False: self.widget.set_click_through(bool(on)))
        menu.addSeparator()
        menu.addAction("Quit").triggered.connect(self.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        self._menu = menu
        self.tray = tray
        self.sync_tray()
        tray.show()
        return tray

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visible()

    def sync_tray(self) -> None:
        if self.tray is None:
            return
        self.act_toggle.setText("Hide" if self.widget.isVisible() else "Show")
        self.act_mute.setChecked(self.widget.cfg.muted)
        self.act_click.setChecked(self.widget.cfg.click_through)


def build(argv: Optional[List[str]] = None, *,
          idle_seconds: Optional[Callable[[], float]] = None):
    """Returns (app, widget, tray) or None if another instance was told to show itself."""
    app = QApplication.instance() or QApplication(list(argv if argv is not None else sys.argv))
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("campfire")

    server = ensure_single_instance(instance_name())
    if server is None:
        return None

    cfg = config.load_config()
    tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
    if not tray_ok:
        cfg.click_through = False  # no tray = no way back from click-through
    state = sim.SimState(fuel=config.load_state())
    tuning = sim.Tuning(cfg.idle_to_embers_s, cfg.recover_s)
    audio = AudioEngine(SOUNDS_DIR, config.cache_dir())
    widget = CampfireWidget(cfg, audio, state, tuning, idle_seconds or idle.seconds)
    shell = Shell(app, widget, audio, server)
    widget.shell = shell
    tray = shell.make_tray() if tray_ok else None
    widget.show()
    return app, widget, tray


def main(argv: Optional[List[str]] = None) -> int:
    built = build(argv)
    if built is None:
        return 0
    app, widget, _tray = built
    shell = widget.shell
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: shell.quit())
    pump = QTimer()  # lets Python signal handlers run
    pump.setInterval(250)
    pump.timeout.connect(lambda: None)
    pump.start()
    smoke = os.environ.get("CAMPFIRE_SMOKE_MS")
    if smoke:
        try:
            QTimer.singleShot(int(smoke), shell.quit)
        except ValueError:
            pass
    app.exec()
    shell.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
