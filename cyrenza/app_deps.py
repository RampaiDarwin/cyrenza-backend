"""
Shared dependencies injected via Depends() across all routers.
"""

from cyrenza.auth.middleware import AuthContext, get_current_user  # noqa: F401
from cyrenza.config import get_settings  # noqa: F401
from cyrenza.db import (  # noqa: F401
    get_identity_session,
    get_platform_session,
    get_redis,
    get_session,
    get_worker_session,
)

settings = get_settings()
