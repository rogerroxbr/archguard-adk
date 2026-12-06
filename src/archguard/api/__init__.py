"""FastAPI HTTP and SSE interface for ArchGuard."""

from archguard.api.app import app, create_app

__all__ = ["app", "create_app"]
