from fastapi import Request, HTTPException, Depends
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from typing import Optional
from ...utils.config import get_settings
from ...utils.logger import get_logger

logger = get_logger()
settings = get_settings()

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


async def verify_api_key(
    api_key: Optional[str] = Depends(api_key_header),
    bearer: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> str:
    effective_key = api_key
    if bearer:
        effective_key = bearer.credentials

    if not effective_key:
        raise HTTPException(
            status_code=401,
            detail="API Key is required. Use X-API-Key header or Authorization: Bearer <api_key>",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if effective_key != settings.api_key:
        logger.warning(f"Invalid API key attempt: {effective_key[:8]}...")
        raise HTTPException(
            status_code=403,
            detail="Invalid API Key",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return effective_key


async def optional_api_key(
    api_key: Optional[str] = Depends(api_key_header),
    bearer: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[str]:
    effective_key = api_key
    if bearer:
        effective_key = bearer.credentials

    if effective_key and effective_key == settings.api_key:
        return effective_key
    return None
