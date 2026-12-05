"""Tests create and drop schemas: they must run against a local database."""

from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


def is_local_db(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOCAL_HOSTS
