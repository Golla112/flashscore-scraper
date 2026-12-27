"""API route tests: optional token auth and the statistics cache."""
import io
import json
from pathlib import Path

import bottle

import config
import routes  # noqa: F401  (mounts the routes on bottle's default app)
from flashscore import matches

FIXTURES = Path(__file__).with_name("flashscore") / "fixtures"


def _get(path, headers=None):
    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "SERVER_NAME": "test",
        "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(b""),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    for name, value in (headers or {}).items():
        environ["HTTP_" + name.upper().replace("-", "_")] = value

    captured = {}

    def start_response(status, response_headers, exc_info=None):
        captured["status"] = status
        captured["headers"] = response_headers

    body = b"".join(bottle.default_app()(environ, start_response))
    return captured["status"], captured["headers"], json.loads(body)


def test_health_stays_open_and_api_needs_the_token(monkeypatch):
    monkeypatch.setattr(config, "SCRAPER_API_TOKEN", "secret-token")

    status, _, body = _get("/health")
    assert status.startswith("200")
    assert body["status"] == "ok"

    status, headers, body = _get("/matches/details")
    assert status.startswith("401")
    assert body["error"].startswith("Unauthorized")
    assert any(name.lower() == "www-authenticate" for name, _ in headers)


def test_token_is_accepted_as_api_key_or_bearer(monkeypatch):
    monkeypatch.setattr(config, "SCRAPER_API_TOKEN", "secret-token")

    status, _, _ = _get("/matches/details", {"X-API-Key": "wrong"})
    assert status.startswith("401")

    # With a valid token the request reaches schema validation (400: no match).
    status, _, _ = _get("/matches/details", {"X-API-Key": "secret-token"})
    assert status.startswith("400")

    status, _, _ = _get("/matches/details", {"Authorization": "Bearer secret-token"})
    assert status.startswith("400")


def test_api_is_open_when_no_token_is_configured(monkeypatch):
    monkeypatch.setattr(config, "SCRAPER_API_TOKEN", None)
    status, _, _ = _get("/matches/details")
    assert status.startswith("400")


def _clear_stats_cache():
    with matches._STATS_CACHE_LOCK:
        matches._STATS_CACHE.clear()


def test_finished_match_statistics_are_cached(monkeypatch):
    calls = []
    core = {"DA": "3", "DB": "100", "DC": "1700000000", "DV": "1"}
    text = (FIXTURES / "match_statistics.txt").read_text(encoding="utf-8")

    def fake_core(match_id):
        calls.append(("core", match_id))
        return core

    def fake_feed(name, *, optional=True):
        calls.append(("feed", name))
        return text

    monkeypatch.setattr(matches, "_core", fake_core)
    monkeypatch.setattr(matches, "_feed", fake_feed)
    monkeypatch.setattr(matches, "run_parallel", lambda fns: [fn() for fn in fns])
    monkeypatch.setattr(config, "STATS_FINISHED_CACHE_TTL", 60)
    _clear_stats_cache()
    try:
        first = matches.get_statistics("GCxZ2uHc")
        # A pasted link resolves to the same match id and shares the cache row.
        second = matches.get_statistics("https://www.flashscore.com/match/GCxZ2uHc/")

        assert calls == [("core", "GCxZ2uHc"), ("feed", "df_st_1_GCxZ2uHc")]
        assert first is second
        assert first["status"] == "finished"

        top = first["periods"][0]["groups"][0]["statistics"]
        corner = next(s for s in top if s["name"] == "Corner kicks")
        assert (corner["home_value"], corner["away_value"]) == (1, 7)
    finally:
        _clear_stats_cache()
