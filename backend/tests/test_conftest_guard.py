from tests.dbguard import is_local_db


def test_local_urls_are_local():
    assert is_local_db("postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    assert is_local_db("postgresql://postgres:postgres@localhost:54322/postgres")


def test_hosted_urls_are_not_local():
    assert not is_local_db("postgresql://postgres.abcd:pw@aws-0-eu-central-1.pooler.supabase.com:5432/postgres")
    assert not is_local_db("postgresql://postgres:pw@db.abcd.supabase.co:5432/postgres")
