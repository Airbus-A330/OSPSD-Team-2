"""Small process-local request limits for authentication and mutation paths."""

from collections import OrderedDict
import hashlib
import logging
import threading
import time
from collections.abc import Callable

from fastapi import FastAPI, Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

logger = logging.getLogger(__name__)


class RequestLimits(BaseHTTPMiddleware):
    """Bound sensitive requests per peer and credential within one process."""

    def __init__(self, app, *, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(app)
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path, method = request.url.path, request.method
        if path in {"/auth/google", "/auth/ci/session"} and method == "POST":
            category, limit = "login", 10
        elif (
            path.startswith("/connections/")
            and path.endswith("/callback")
            and method == "GET"
        ):
            category, limit = "oauth_callback", 30
        elif path == "/agent/requests" and method == "POST":
            category, limit = "agent", 30
        elif method in {"POST", "PUT", "PATCH", "DELETE"} and (
            path.startswith("/approved/") or path.startswith("/connections")
        ):
            category, limit = "write", 30
        else:
            return await call_next(request)
        peer = request.client.host if request.client else "unknown"
        auth = request.headers.get("authorization", "")
        credential_hash = (
            hashlib.sha256(auth.encode()).hexdigest() if auth else "anonymous"
        )
        keys = [(category, f"ip:{peer}")]
        if category != "login" and auth:
            keys.append((category, f"session:{credential_hash}"))
        now = self._clock()
        with self._lock:
            for key in keys:
                start, count = self._windows.get(key, (now, 0))
                if now - start >= 60:
                    start, count = now, 0
                if count >= limit:
                    logger.warning("request rate limit exceeded: %s", category)
                    return JSONResponse(
                        {"detail": "Rate limit exceeded; try again later"},
                        status_code=429,
                        headers={"Retry-After": str(max(1, int(60 - (now - start))))},
                    )
            for key in keys:
                start, count = self._windows.get(key, (now, 0))
                if now - start >= 60:
                    start, count = now, 0
                self._windows[key] = (start, count + 1)
                self._windows.move_to_end(key)
            while len(self._windows) > 4096:
                self._windows.popitem(last=False)
        return await call_next(request)


def install_limits(app: FastAPI) -> None:
    """Install the local limiter on an API or agent process."""
    app.add_middleware(RequestLimits)
