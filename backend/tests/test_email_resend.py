"""Resend email service: payload, auth header, failure handling."""
import services.email as email_mod


class FakeResp:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


def _configure(monkeypatch):
    monkeypatch.setattr(email_mod, "RESEND_KEY", "re_test_key")
    monkeypatch.setattr(email_mod, "EMAIL_FROM", "support@enrolpulse.com")


def test_send_email_posts_to_resend(monkeypatch):
    _configure(monkeypatch)
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, json=json)
        return FakeResp(200)

    monkeypatch.setattr(email_mod.httpx, "post", fake_post)
    assert email_mod.send_email("a@b.com", "Hi", "Body") is True
    assert seen["url"] == "https://api.resend.com/emails"
    assert seen["headers"]["Authorization"] == "Bearer re_test_key"
    assert seen["json"] == {"from": "support@enrolpulse.com", "to": ["a@b.com"],
                             "subject": "Hi", "text": "Body"}


def test_send_email_http_failure_returns_false(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(email_mod.httpx, "post",
                        lambda *a, **k: FakeResp(401, "unauthorized"))
    sent, err = email_mod.send_email_detailed("a@b.com", "Hi", "Body")
    assert sent is False and err == "resend_http_401"


def test_send_email_unconfigured_is_noop(monkeypatch):
    monkeypatch.setattr(email_mod, "RESEND_KEY", "")
    monkeypatch.setattr(email_mod, "EMAIL_FROM", "")
    assert email_mod.email_configured() is False
    assert email_mod.send_email("a@b.com", "Hi", "Body") is False
