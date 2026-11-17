import os
import tempfile

import pytest

os.environ.setdefault("VE_API_TOKEN", "test-token")


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("VE_API_TOKEN", "test-token")
    monkeypatch.setenv("VE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VE_ALLOW_PRIVATE_HOSTS", "1")
    monkeypatch.setenv("VE_ALLOW_HTTP", "1")
