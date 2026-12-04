"""Firebase Authentication integration.

Firebase is optional: the app supports first-party JWT auth so a single owner
can run without a Firebase project. When FIREBASE_PROJECT_ID is configured and
`google-auth` is installed, ID tokens are verified properly (signature, issuer,
expiry, audience).
"""
from __future__ import annotations

import logging

from app.core.config import settings
from app.core.errors import DependencyUnavailable, Unauthorized

logger = logging.getLogger(__name__)


def firebase_ready() -> bool:
    return bool(settings.firebase_project_id)


def verify_id_token(id_token: str) -> dict:
    if not id_token:
        raise Unauthorized("Missing Firebase ID token")
    if not settings.firebase_project_id:
        raise DependencyUnavailable(
            "Firebase Authentication is not configured. Set FIREBASE_PROJECT_ID and provide "
            "service-account credentials, or use email/password sign-in."
        )
    try:
        import google.auth.transport.requests  # noqa: F401
        import google.oauth2.id_token  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on deployment extras
        raise DependencyUnavailable(
            "google-auth is not installed; add it to the backend image to use Firebase sign-in."
        ) from exc

    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    try:
        claims = google_id_token.verify_firebase_token(
            id_token, google_requests.Request(), audience=settings.firebase_project_id
        )
    except Exception as exc:  # google raises several exception types
        logger.warning("firebase token verification failed: %s", exc)
        raise Unauthorized("Firebase ID token is invalid or expired") from exc
    return claims or {}
