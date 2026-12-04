import os

import pytest


@pytest.fixture(autouse=True)
def isolated_configuration(monkeypatch, request, tmp_path):
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("autosense.config.PROJECT_ENV", None)
    for name in list(os.environ):
        if name in {
            "GOOGLE_API_KEY",
            "GEMINI_API_KEY",
            "GOOGLE_GENAI_HTTP_CLIENT",
        } or name.startswith("AUTOSENSE_"):
            monkeypatch.delenv(name)
