"""
Shared dependencies injected via Depends() across all routers.
"""

from cyrenza.auth.middleware import get_current_user, AuthContext  # noqa: F401
from cyrenza.db import get_session, get_redis  # noqa: F401
from cyrenza.config import get_settings  # noqa: F401

settings = get_settings()
