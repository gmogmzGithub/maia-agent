"""Django settings used solely by the isolated browser lab."""

import os

from maia import settings as base_settings
from maia.settings import *  # noqa: F403

GOOGLE_CALENDAR_API_ROOT = "http://model:8080/calendar/v3/"

pool_size = int(os.environ.get("MAIA_E2E_DB_POOL_MAX", "0"))
if pool_size:
    DATABASES = {**base_settings.DATABASES, "default": {
        **base_settings.DATABASES["default"],
        "OPTIONS": {"pool": {"min_size": 2, "max_size": pool_size}},
    }}
