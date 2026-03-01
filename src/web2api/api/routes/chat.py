from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from typing import List, Optional, Dict, Any, Union, AsyncGenerator
from pydantic import BaseModel, Field
from enum import Enum
import json
import asyncio
import time
import uuid

from ..middleware.auth import verify_api_key
from ...services.message_service import get_message_service
from ...utils.logger import get_logger

logger = get_logger()

router = APIRouter(prefix="/v1", tags=["chat"])


class ChatMessage(BaseModel):
    role: str = Field(..., description="消息角色: system, user, assistant")
    content: str = Field(..., description="消息内容")


class ChatCompletionRequest(BaseModel):
    model: str = Field(default="doubao", description="模型名称，对应平台名称")
    messages: List[ChatMessage] = Field(..., description="对话消息列表")
    temperature: Optional[float] = Field(default=0.7, ge=0, le=2)
    max_tokens: Optional[int] = Field(default=None)
    stream: Optional[bool] = Field(default=False, description="是否流式返回")
    platform: Optional[str] = Field(default=None, description="目标平台，默认使用model字段")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "model": "doubao",
                    "messages": [{"role": "user", "content": "你好，请介绍一下你自己"}],
                    "stream": False,
                }
            ]
        }
    }


class ChatCompletionChoice(BaseModel):
    index: int
    message: ChatMessage
    finish_reason: str


class ChatCompletionUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: List[ChatCompletionChoice]
    usage: ChatCompletionUsage


class ChatCompletionChunk(BaseModel):
    id: str
    object: str = "chat.completion.chunk"
    created: int
    model: str
    choices: List[Dict[str, Any]]


class ModelInfo(BaseModel):
    id: str
    object: str = "model"
    created: int
    owned_by: str


class ModelListResponse(BaseModel):
    object: str = "list"
    data: List[ModelInfo]


def _get_platform_from_model(model: str) -> str:
    model_mapping = {
        "doubao": "doubao",
        "豆包": "doubao",
        "gpt-4": "doubao",
        "gpt-3.5-turbo": "doubao",
        "gpt-4o": "doubao",
        "gpt-4o-mini": "doubao",
        "claude-3-opus": "doubao",
        "claude-3-sonnet": "doubao",
        "claude-3-haiku": "doubao",
    }
    return model_mapping.get(model.lower(), model.lower())


def _extract_last_user_message(messages: List[ChatMessage]) -> str:
    for msg in reversed(messages):
        if msg.role == "user":
            return msg.content
    return messages[-1].content if messages else ""


async def _send_and_wait_response(platform: str, content: str, timeout: int = 120) -> str:
    message_service = get_message_service()
    message_id = await message_service.enqueue_message(
        content=content,
        platform=platform,
    )

    start_time = time.time()
    while time.time() - start_time < timeout:
        result = await message_service.get_message_result(message_id)
        if result:
            if result.get("status") == "completed":
                return result.get("result", "")
            elif result.get("status") == "failed":
                raise Exception(result.get("error", "Message processing failed"))
        await asyncio.sleep(0.5)

    raise Exception("Timeout waiting for response")


@router.post(
    "/chat/completions",
    response_model=ChatCompletionResponse,
    responses={
        401: {"description": "Unauthorized"},
        400: {"description": "Bad Request"},
        500: {"description": "Internal Server Error"},
    },
    summary="聊天补全接口 (OpenAI 兼容)",
    description="OpenAI 兼容的聊天补全接口，支持流式和非流式响应",
)
async def chat_completions(request: ChatCompletionRequest, api_key: str = Depends(verify_api_key)):
    logger.info("=" * 80)
    logger.info("Cherry Studio Request Received")
    logger.info("=" * 80)
    logger.info(f"API Key: {api_key[:8]}...")
    logger.info(f"Request Model: {request.model}")
    logger.info(f"Request Platform: {request.platform}")
    logger.info(f"Request Stream: {request.stream}")
    logger.info(f"Request Temperature: {request.temperature}")
    logger.info(f"Request Max Tokens: {request.max_tokens}")
    logger.info(f"Request Messages Count: {len(request.messages)}")
    
    for i, msg in enumerate(request.messages):
        logger.info(f"  Message[{i}] - Role: {msg.role}, Content: {msg.content[:100]}...")
    
    platform = request.platform or _get_platform_from_model(request.model)
    logger.info(f"Resolved Platform: {platform}")

    supported_platforms = ["doubao"]
    if platform not in supported_platforms:
        logger.error(f"Unsupported platform: {platform}")
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform: {platform}. Supported platforms: {supported_platforms}",
        )

    content = _extract_last_user_message(request.messages)
    if not content:
        logger.error("No user message found in request")
        raise HTTPException(status_code=400, detail="No user message found")

    logger.info(f"Extracted User Content: {content[:100]}...")
    logger.info(f"Starting message processing for platform: {platform}")

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created_time = int(time.time())

    if request.stream:
        return StreamingResponse(
            _stream_response(platform, content, completion_id, created_time, request.model),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    try:
        result = await _send_and_wait_response(platform, content)

        return ChatCompletionResponse(
            id=completion_id,
            created=created_time,
            model=request.model,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatMessage(role="assistant", content=result),
                    finish_reason="stop",
                )
            ],
            usage=ChatCompletionUsage(
                prompt_tokens=len(content),
                completion_tokens=len(result),
                total_tokens=len(content) + len(result),
            ),
        )

    except Exception as e:
        logger.error(f"Chat completion error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


async def _stream_response(
    platform: str,
    content: str,
    completion_id: str,
    created_time: int,
    model: str,
) -> AsyncGenerator[str, None]:
    message_service = get_message_service()
    try:
        message_id = await message_service.enqueue_message(content=content, platform=platform)

        last_result = ""
        timeout = 120
        start_time = time.time()

        while time.time() - start_time < timeout:
            result = await message_service.get_message_result(message_id)

            if result:
                status = result.get("status")
                current_result = result.get("result", "")

                if current_result and len(current_result) > len(last_result):
                    new_content = current_result[len(last_result) :]
                    if new_content:
                        chunk = ChatCompletionChunk(
                            id=completion_id,
                            created=created_time,
                            model=model,
                            choices=[
                                {
                                    "index": 0,
                                    "delta": {"content": new_content},
                                    "finish_reason": None,
                                }
                            ],
                        )
                        yield f"data: {chunk.model_dump_json()}\n\n"
                        last_result = current_result

                if status == "completed":
                    chunk = ChatCompletionChunk(
                        id=completion_id,
                        created=created_time,
                        model=model,
                        choices=[
                            {
                                "index": 0,
                                "delta": {},
                                "finish_reason": "stop",
                            }
                        ],
                    )
                    yield f"data: {chunk.model_dump_json()}\n\n"
                    yield "data: [DONE]\n\n"
                    break

                elif status == "failed":
                    error_chunk = {
                        "id": completion_id,
                        "object": "error",
                        "error": {"message": result.get("error", "Unknown error"), "type": "processing_error"},
                    }
                    yield f"data: {json.dumps(error_chunk)}\n\n"
                    break

            await asyncio.sleep(0.3)

        else:
            error_chunk = {
                "id": completion_id,
                "object": "error",
                "error": {"message": "Timeout waiting for response", "type": "timeout_error"},
            }
            yield f"data: {json.dumps(error_chunk)}\n\n"

    except Exception as e:
        logger.error(f"Stream error: {e}")
        error_chunk = {
            "id": completion_id,
            "object": "error",
            "error": {"message": str(e), "type": "internal_error"},
        }
        yield f"data: {json.dumps(error_chunk)}\n\n"


@router.get(
    "/models",
    response_model=ModelListResponse,
    summary="获取可用模型列表",
    description="返回所有可用的模型列表 (OpenAI 兼容)",
)
async def list_models():
    models = [
        ModelInfo(id="doubao", object="model", created=1700000000, owned_by="byteDance"),
        ModelInfo(id="gpt-4", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="gpt-3.5-turbo", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="gpt-4o", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="gpt-4o-mini", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="claude-3-opus", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="claude-3-sonnet", object="model", created=1700000000, owned_by="web2api"),
        ModelInfo(id="claude-3-haiku", object="model", created=1700000000, owned_by="web2api"),
    ]
    return ModelListResponse(object="list", data=models)


@router.get(
    "/models/{model_id}",
    response_model=ModelInfo,
    summary="获取模型信息",
    description="获取指定模型的详细信息 (OpenAI 兼容)",
)
async def get_model(model_id: str):
    model_mapping = {
        "doubao": ModelInfo(id="doubao", object="model", created=1700000000, owned_by="byteDance"),
        "gpt-4": ModelInfo(id="gpt-4", object="model", created=1700000000, owned_by="web2api"),
        "gpt-3.5-turbo": ModelInfo(id="gpt-3.5-turbo", object="model", created=1700000000, owned_by="web2api"),
        "gpt-4o": ModelInfo(id="gpt-4o", object="model", created=1700000000, owned_by="web2api"),
        "gpt-4o-mini": ModelInfo(id="gpt-4o-mini", object="model", created=1700000000, owned_by="web2api"),
        "claude-3-opus": ModelInfo(id="claude-3-opus", object="model", created=1700000000, owned_by="web2api"),
        "claude-3-sonnet": ModelInfo(id="claude-3-sonnet", object="model", created=1700000000, owned_by="web2api"),
        "claude-3-haiku": ModelInfo(id="claude-3-haiku", object="model", created=1700000000, owned_by="web2api"),
    }

    if model_id not in model_mapping:
        raise HTTPException(status_code=404, detail=f"Model not found: {model_id}")

    return model_mapping[model_id]
