from pydantic import BaseModel, Field
from typing import Optional, List, Any
from enum import Enum


class MessagePriority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class MessageStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class SendMessageRequest(BaseModel):
    content: str = Field(..., description="消息内容", min_length=1, max_length=10000)
    platform: str = Field(..., description="目标AI平台", examples=["doubao"])
    conversation_id: Optional[str] = Field(None, description="会话ID，用于继续对话")
    priority: MessagePriority = Field(MessagePriority.NORMAL, description="消息优先级")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"content": "你好，请介绍一下你自己", "platform": "doubao", "priority": "normal"}
            ]
        }
    }


class SendMessageResponse(BaseModel):
    message_id: str = Field(..., description="消息ID")
    status: MessageStatus = Field(..., description="消息状态")
    created_at: str = Field(..., description="创建时间")


class MessageStatusResponse(BaseModel):
    message_id: str = Field(..., description="消息ID")
    status: MessageStatus = Field(..., description="消息状态")
    created_at: str = Field(..., description="创建时间")
    started_at: Optional[str] = Field(None, description="开始处理时间")
    completed_at: Optional[str] = Field(None, description="完成时间")
    retry_count: int = Field(0, description="重试次数")


class MessageResultResponse(BaseModel):
    message_id: str = Field(..., description="消息ID")
    status: MessageStatus = Field(..., description="消息状态")
    result: Optional[str] = Field(None, description="AI响应结果")
    error: Optional[str] = Field(None, description="错误信息")
    completed_at: Optional[str] = Field(None, description="完成时间")


class PlatformInfo(BaseModel):
    name: str = Field(..., description="平台名称")
    display_name: str = Field(..., description="显示名称")
    url: str = Field(..., description="平台URL")
    description: str = Field(..., description="平台描述")


class LoginInitResponse(BaseModel):
    success: bool = Field(..., description="是否成功")
    status: Optional[str] = Field(None, description="登录状态")
    message: Optional[str] = Field(None, description="提示信息")
    platform: Optional[str] = Field(None, description="平台名称")
    url: Optional[str] = Field(None, description="登录URL")
    error: Optional[str] = Field(None, description="错误信息")


class LoginStatusResponse(BaseModel):
    success: bool = Field(..., description="是否成功")
    platform: Optional[str] = Field(None, description="平台名称")
    logged_in: bool = Field(..., description="是否已登录")
    error: Optional[str] = Field(None, description="错误信息")


class ErrorResponse(BaseModel):
    error: str = Field(..., description="错误类型")
    message: str = Field(..., description="错误信息")
    detail: Optional[Any] = Field(None, description="详细信息")
