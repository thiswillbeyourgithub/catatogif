"""Tests of scripts/app_config.py: validation of the ANALYTICS_* variables, outputs.

Written by Claude Code (Opus 5.5).
"""
import click
import pytest

import app_config as ac

URL = "https://u.example.org/script.js"


@pytest.fixture
def env(monkeypatch):
    for name in ("ANALYTICS_URL", "ANALYTICS_WEBSITE_ID", "ANALYTICS_DNT", "ANALYTICS_SRI"):
        monkeypatch.delenv(name, raising=False)

    def setenv(**values):
        for name, value in values.items():
            monkeypatch.setenv(f"ANALYTICS_{name}", value)

    return setenv


def test_off_by_default(env):
    assert ac.analytics()["url"] == ""
    assert '"url": ""' in ac.app_config_js()
    assert "script-src 'self';" in ac.csp(ac.analytics()["origin"])


def test_on_with_dnt_by_default(env):
    env(URL=URL, WEBSITE_ID="841c23e6-0181")
    a = ac.analytics()
    assert (a["origin"], a["dnt"]) == ("https://u.example.org", "true")
    assert "script-src 'self' https://u.example.org;" in ac.csp(a["origin"])
    assert "connect-src 'self' https://u.example.org;" in ac.csp(a["origin"])


@pytest.mark.parametrize(
    "values",
    [
        {"URL": URL},  # half a setup
        {"WEBSITE_ID": "abc"},
        {"URL": "https://u.example.org/s.js?x=1", "WEBSITE_ID": "abc"},  # query string
        {"URL": "javascript:alert(1)", "WEBSITE_ID": "abc"},
        {"URL": URL, "WEBSITE_ID": "a\"b"},
        {"URL": URL, "WEBSITE_ID": "abc", "DNT": "maybe"},
        {"URL": URL, "WEBSITE_ID": "abc", "SRI": "md5-xyz"},
    ],
)
def test_malformed_values_stop_the_deploy(env, values):
    env(**values)
    with pytest.raises(click.ClickException):
        ac.analytics()


def test_dnt_can_be_turned_off(env):
    env(URL=URL, WEBSITE_ID="abc", DNT="0")
    assert ac.analytics()["dnt"] == "false"


def test_cache_policy():
    assert "immutable" in ac.cache_control("/gifs/item05_40.75-49.50.9b1e04aa.gif")
    assert ac.cache_control("/index.html") == "no-cache"
    assert ac.cache_control("/js/app.js") == "no-cache"


def test_caddy_snippet_holds_every_header():
    snippet = ac.caddy_snippet("https://u.example.org")
    for name, value in ac.security_headers("https://u.example.org").items():
        assert f'{name} "{value}"' in snippet
