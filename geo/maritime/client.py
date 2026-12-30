"""Typed, loopback-only client for the CPU Maritime binding."""

from contextlib import contextmanager

import httpx
from geonemo.client import GeoNeMoClient

from geo.settings import API


@contextmanager
def services():
    with (
        httpx.Client(trust_env=False, timeout=45, follow_redirects=False) as http,
        GeoNeMoClient(API, project_id="default", client=http, timeout=45) as api,
    ):
        yield api
