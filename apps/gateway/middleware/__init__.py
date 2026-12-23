"""Middleware gateway: request_id, batas body, header keamanan."""

from apps.gateway.middleware.security import SecurityMiddleware

__all__ = ["SecurityMiddleware"]
