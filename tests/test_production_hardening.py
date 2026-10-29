"""Settings that must differ between development and a public deployment."""

import re
from pathlib import Path

import pytest
from starlette.middleware.cors import CORSMiddleware

from src.api import main

ROOT = Path(__file__).resolve().parents[1]


def test_loopback_origins_are_allowed_in_development(monkeypatch):
    monkeypatch.setattr(main, "_IS_PRODUCTION", False)
    pattern = main._cors_origin_regex()
    assert pattern
    assert re.match(pattern, "http://localhost:5173")
    assert re.match(pattern, "http://127.0.0.1:4173")


def test_loopback_origins_are_not_trusted_in_production(monkeypatch):
    """CORS_ORIGINS names the real origins there."""
    monkeypatch.setattr(main, "_IS_PRODUCTION", True)
    assert main._cors_origin_regex() is None


def test_the_app_uses_the_helper_for_its_cors_regex():
    """A hardcoded regex here would bypass the production check above."""
    cors = [m for m in main.app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors) == 1
    assert cors[0].kwargs["allow_origin_regex"] == main._cors_origin_regex()


@pytest.mark.parametrize("directive", ["USER newsintel", "useradd"])
def test_the_api_image_drops_root(directive):
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert directive in dockerfile


def test_the_api_image_switches_user_after_copying_the_app():
    """Switching earlier would leave COPY and chown running unprivileged."""
    lines = (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()
    user_at = next(i for i, line in enumerate(lines) if line.startswith("USER "))
    copy_at = max(i for i, line in enumerate(lines) if line.startswith("COPY "))
    assert user_at > copy_at


def test_nltk_data_is_readable_by_the_runtime_user():
    """Downloading into root's home would leave the corpora unreadable."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "NLTK_DATA=/usr/local/share/nltk_data" in dockerfile
    assert "download_dir='$NLTK_DATA'" in dockerfile
