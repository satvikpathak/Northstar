"""The weekly check-in can be triggered by Cloud Scheduler with a bearer secret (scale-to-zero safe)."""

import pytest

from app.config import get_settings

CRON = "c" * 40


def test_cron_is_404_when_not_configured(client):
    assert client.post("/api/cron/checkin", headers={"Authorization": f"Bearer {CRON}"}).status_code == 404


@pytest.mark.parametrize("auth", [None, "Bearer wrong", f"Bearer {CRON}x", CRON, f"Basic {CRON}"])
def test_cron_refuses_bad_auth(client, monkeypatch, auth):
    monkeypatch.setattr(get_settings(), "cron_secret", CRON)
    headers = {"Authorization": auth} if auth else {}
    assert client.post("/api/cron/checkin", headers=headers).status_code == 401


def test_cron_is_post_only(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "cron_secret", CRON)
    assert client.get("/api/cron/checkin", headers={"Authorization": f"Bearer {CRON}"}).status_code == 405


def test_cron_runs_the_checkins(client, monkeypatch):
    import app.api.ops as ops

    calls = []

    async def fake_run_all():
        calls.append(1)
        return 3

    monkeypatch.setattr(get_settings(), "cron_secret", CRON)
    monkeypatch.setattr(ops, "run_all_checkins", fake_run_all)
    res = client.post("/api/cron/checkin", headers={"Authorization": f"Bearer {CRON}"})
    assert res.status_code == 200 and res.json() == {"nudges": 3} and calls == [1]
