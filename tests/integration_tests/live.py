"""Shared settings for the live tests: they run only with CAPSULATE_LIVE=1 and an API key."""

from __future__ import annotations

import os

import pytest

TEMPLATE = os.environ.get("CAPSULATE_LIVE_TEMPLATE") or "ubuntu-22.04-headless"
SIZE = os.environ.get("CAPSULATE_SIZE") or "1c2g"
BASE_URL = os.environ.get("CAPSULATE_BASE_URL") or None

skip_unless_live = pytest.mark.skipif(
    os.environ.get("CAPSULATE_LIVE") != "1" or not os.environ.get("CAPSULATE_API_KEY"),
    reason="live test: set CAPSULATE_LIVE=1 and CAPSULATE_API_KEY (it launches capsules and spends a few credits)",
)
