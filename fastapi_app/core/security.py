"""
Security and authentication dependencies.
"""

import secrets
from typing import Optional
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader
from core.config import API_KEY, API_KEY_NAME

api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)


async def require_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """
    Dependency guarding every mutating route.
    Fails closed: if API_KEY is not configured the route is unavailable (503)
    rather than open to everyone.
    """
    expected = API_KEY
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="API_KEY is not configured on the server. "
                   "Set the API_KEY environment variable to enable this endpoint.",
        )
    if not api_key or not secrets.compare_digest(api_key.encode('utf-8'), expected.encode('utf-8')):
        raise HTTPException(
            status_code=401,
            detail=f"Missing or invalid {API_KEY_NAME} header",
        )
    return api_key
