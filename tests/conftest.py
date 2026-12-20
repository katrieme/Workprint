"""Réglages communs aux tests."""

import pytest


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """Les tests ne lisent jamais le cache d'icônes des navigateurs de la machine."""
    from workprint_server import favicons

    monkeypatch.setattr(favicons, "sources", lambda: [])
