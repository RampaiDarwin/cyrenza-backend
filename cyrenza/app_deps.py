"""
Shared dependencies injected via Depends() across all routers.
"""

from cyrenza.auth.middleware import AuthContext, get_current_user  # noqa: F401
from cyrenza.config import get_settings  # noqa: F401
from cyrenza.db import get_redis, get_session  # noqa: F401

settings = get_settings()
