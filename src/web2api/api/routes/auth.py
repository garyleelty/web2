from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional
from ..schemas.messages import LoginInitResponse, LoginStatusResponse, ErrorResponse
from ..middleware.auth import verify_api_key
from ...services.message_service import get_message_service
from ...utils.logger import get_logger

logger = get_logger()

router = APIRouter(prefix="/v1/auth", tags=["authentication"])


@router.get(
    "/login/{platform}",
    response_model=LoginInitResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        400: {"model": ErrorResponse, "description": "Bad Request"},
    },
    summary="初始化登录",
    description="打开指定平台的登录页面，等待用户登录",
)
async def init_login(platform: str, api_key: str = Depends(verify_api_key)):
    logger.info(f"Init login for platform: {platform}")
    message_service = get_message_service()

    supported_platforms = ["doubao"]
    if platform not in supported_platforms:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {platform}. Supported platforms: {supported_platforms}",
        )

    result = await message_service.init_login(platform)
    return LoginInitResponse(**result)


@router.get(
    "/status/{platform}",
    response_model=LoginStatusResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        400: {"model": ErrorResponse, "description": "Bad Request"},
    },
    summary="检查登录状态",
    description="检查指定平台的登录状态",
)
async def check_login_status(platform: str, api_key: str = Depends(verify_api_key)):
    logger.info(f"Check login status for platform: {platform}")
    message_service = get_message_service()

    supported_platforms = ["doubao"]
    if platform not in supported_platforms:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {platform}. Supported platforms: {supported_platforms}",
        )

    result = await message_service.check_login(platform)
    return LoginStatusResponse(**result)


@router.get(
    "/wait/{platform}",
    response_model=LoginStatusResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        400: {"model": ErrorResponse, "description": "Bad Request"},
        408: {"model": ErrorResponse, "description": "Request Timeout"},
    },
    summary="等待登录完成",
    description="等待用户完成登录操作，阻塞直到登录成功或超时",
)
async def wait_for_login(
    platform: str,
    timeout: int = Query(300, description="超时时间（秒）", ge=30, le=600),
    api_key: str = Depends(verify_api_key),
):
    logger.info(f"Wait for login on platform: {platform}, timeout: {timeout}s")
    message_service = get_message_service()

    supported_platforms = ["doubao"]
    if platform not in supported_platforms:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {platform}. Supported platforms: {supported_platforms}",
        )

    result = await message_service.wait_login(platform, timeout=timeout * 1000)
    return LoginStatusResponse(**result)
