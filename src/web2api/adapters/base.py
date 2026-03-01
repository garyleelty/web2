from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, AsyncGenerator
from playwright.async_api import Page
from enum import Enum


class MessageStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class LoginStatus(str, Enum):
    NOT_LOGGED_IN = "not_logged_in"
    LOGGING_IN = "logging_in"
    LOGGED_IN = "logged_in"
    LOGIN_FAILED = "login_failed"


class PlatformInfo:
    def __init__(
        self,
        name: str,
        display_name: str,
        url: str,
        login_url: Optional[str] = None,
        description: str = "",
    ):
        self.name = name
        self.display_name = display_name
        self.url = url
        self.login_url = login_url or url
        self.description = description


class BaseAdapter(ABC):
    platform_info: PlatformInfo

    @abstractmethod
    async def check_login_status(self, page: Page) -> bool:
        pass

    @abstractmethod
    async def wait_for_login(self, page: Page, timeout: int = 300000) -> bool:
        pass

    @abstractmethod
    async def send_message(self, page: Page, message: str) -> str:
        pass

    @abstractmethod
    async def get_response(self, page: Page, message_id: str) -> AsyncGenerator[str, None]:
        pass

    @abstractmethod
    async def create_new_chat(self, page: Page) -> None:
        pass

    @abstractmethod
    def get_login_selectors(self) -> Dict[str, str]:
        pass

    @abstractmethod
    def get_chat_selectors(self) -> Dict[str, str]:
        pass

    def get_platform_info(self) -> PlatformInfo:
        return self.platform_info
