from fastapi import APIRouter, Depends, HTTPException, Query
from typing import List
from ..schemas.messages import (
    SendMessageRequest,
    SendMessageResponse,
    MessageStatusResponse,
    MessageResultResponse,
    PlatformInfo,
    ErrorResponse,
    MessagePriority,
)
from ..middleware.auth import verify_api_key
from ...services.message_service import get_message_service
from ...queue.message_queue import MessagePriority as QueuePriority
from ...utils.logger import get_logger

logger = get_logger()

router = APIRouter(prefix="/v1", tags=["messages"])


def _convert_priority(priority: MessagePriority) -> QueuePriority:
    mapping = {
        MessagePriority.LOW: QueuePriority.LOW,
        MessagePriority.NORMAL: QueuePriority.NORMAL,
        MessagePriority.HIGH: QueuePriority.HIGH,
        MessagePriority.URGENT: QueuePriority.URGENT,
    }
    return mapping[priority]


@router.post(
    "/messages/send",
    response_model=SendMessageResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        403: {"model": ErrorResponse, "description": "Forbidden"},
        400: {"model": ErrorResponse, "description": "Bad Request"},
    },
    summary="发送消息",
    description="向指定AI平台发送消息，返回消息ID用于后续查询状态和结果",
)
async def send_message(request: SendMessageRequest, api_key: str = Depends(verify_api_key)):
    logger.info(f"Received message request for platform: {request.platform}")
    message_service = get_message_service()

    supported_platforms = ["doubao"]
    if request.platform not in supported_platforms:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {request.platform}. Supported platforms: {supported_platforms}",
        )

    try:
        message_id = await message_service.enqueue_message(
            content=request.content,
            platform=request.platform,
            priority=_convert_priority(request.priority),
            conversation_id=request.conversation_id,
        )

        return SendMessageResponse(message_id=message_id, status="pending", created_at="now")

    except Exception as e:
        logger.error(f"Error sending message: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get(
    "/messages/{message_id}/status",
    response_model=MessageStatusResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        404: {"model": ErrorResponse, "description": "Not Found"},
    },
    summary="查询消息状态",
    description="根据消息ID查询消息的处理状态",
)
async def get_message_status(message_id: str, api_key: str = Depends(verify_api_key)):
    message_service = get_message_service()
    status = await message_service.get_message_status(message_id)

    if not status:
        raise HTTPException(status_code=404, detail=f"Message not found: {message_id}")

    return MessageStatusResponse(**status)


@router.get(
    "/messages/{message_id}/result",
    response_model=MessageResultResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Unauthorized"},
        404: {"model": ErrorResponse, "description": "Not Found"},
    },
    summary="获取消息结果",
    description="根据消息ID获取AI的响应结果",
)
async def get_message_result(message_id: str, api_key: str = Depends(verify_api_key)):
    message_service = get_message_service()
    result = await message_service.get_message_result(message_id)

    if not result:
        raise HTTPException(status_code=404, detail=f"Message not found: {message_id}")

    return MessageResultResponse(**result)


@router.get(
    "/platforms",
    response_model=List[PlatformInfo],
    summary="获取支持的平台列表",
    description="返回所有支持的AI平台信息",
)
async def get_platforms():
    message_service = get_message_service()
    return message_service.get_supported_platforms()
