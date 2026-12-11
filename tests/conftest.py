import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["CAMPFIRE_NO_AUDIO"] = "1"

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPFIRE_CONFIG_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
