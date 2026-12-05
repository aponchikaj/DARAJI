from scripts.check_db import redact


def test_redact_hides_password_and_keeps_host():
    url = "postgresql://postgres.abcd:secret-pass@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require"
    out = redact(url)
    assert "secret-pass" not in out
    assert "aws-0-eu-central-1.pooler.supabase.com:5432" in out
    assert out.startswith("postgresql://postgres.abcd:***@")


def test_redact_url_without_password():
    assert redact("postgresql://127.0.0.1:54322/postgres") == "postgresql://127.0.0.1:54322/postgres"
