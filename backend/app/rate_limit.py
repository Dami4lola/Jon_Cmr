"""
Per-client rate limits for the endpoints anyone on the internet can call.
"""
from fastapi import Request
from slowapi import Limiter

from .config import settings


def client_ip(request: Request) -> str:
    """
    The caller's IP address as the hosting proxy saw it.

    Behind Railway every request arrives from the proxy, so the peer address alone
    would put all users in one bucket. The LAST X-Forwarded-For entry is the one the
    proxy itself added; earlier entries are whatever the client chose to send.
    """
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


limiter = Limiter(key_func=client_ip, enabled=settings.RATE_LIMIT_ENABLED)
