import asyncio
from typing import Optional, Dict, Any
from ..browser.manager import BrowserManager
from ..queue.message_queue import MessageQueue, Message, MessagePriority, MessageStatus
from ..adapters.base import BaseAdapter
from ..adapters.doubao import DoubaoAdapter
from ..utils.logger import get_logger

logger = get_logger()


class MessageService:
    _instance: Optional["MessageService"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self.browser_manager = BrowserManager()
        self.message_queue = MessageQueue()
        self.adapters: Dict[str, BaseAdapter] = {"doubao": DoubaoAdapter()}
        self._running = False
        self._worker_task: Optional[asyncio.Task] = None
        self._pages: Dict[str, Any] = {}
        self._login_states: Dict[str, bool] = {}
        self._page_lock = asyncio.Lock()

    async def start(self) -> None:
        if self._running:
            return

        self._running = True
        self._worker_task = asyncio.create_task(self._process_messages())
        logger.info("Message service started")

    async def stop(self) -> None:
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

        async with self._page_lock:
            for platform, page in list(self._pages.items()):
                try:
                    if not page.is_closed():
                        await page.close()
                except Exception as e:
                    logger.error(f"Error closing page for {platform}: {e}")
                del self._pages[platform]

        await self.browser_manager.close()
        logger.info("Message service stopped")

    async def enqueue_message(
        self,
        content: str,
        platform: str,
        priority: MessagePriority = MessagePriority.NORMAL,
        conversation_id: Optional[str] = None,
    ) -> str:
        return await self.message_queue.enqueue(
            content=content,
            platform=platform,
            priority=priority,
            conversation_id=conversation_id,
        )

    async def get_message_status(self, message_id: str) -> Optional[Dict[str, Any]]:
        return await self.message_queue.get_status(message_id)

    async def get_message_result(self, message_id: str) -> Optional[Dict[str, Any]]:
        return await self.message_queue.get_result(message_id)

    async def _get_or_create_page(self, platform: str) -> Any:
        async with self._page_lock:
            if platform in self._pages:
                page = self._pages[platform]
                try:
                    if not page.is_closed():
                        await page.evaluate("1")
                        return page
                    else:
                        del self._pages[platform]
                except Exception:
                    del self._pages[platform]

            page = await self.browser_manager.get_page(platform)
            self._pages[platform] = page
            return page

    async def _process_messages(self) -> None:
        logger.info("Message processing worker started")

        while self._running:
            try:
                message = await self.message_queue.wait_for_message(timeout=5.0)
                if not message:
                    continue

                logger.info(f"Processing message: {message.message_id}")
                await self._process_single_message(message)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in message processing loop: {e}")
                await asyncio.sleep(1)

        logger.info("Message processing worker stopped")

    async def _process_single_message(self, message: Message) -> None:
        platform = message.platform
        adapter = self.adapters.get(platform)

        if not adapter:
            await self.message_queue.mark_failed(message.message_id, f"Unknown platform: {platform}")
            return

        try:
            logger.info(f"Getting page for platform: {platform}")
            page = await self._get_or_create_page(platform)

            if not page or page.is_closed():
                raise Exception("Page is closed or invalid")

            if not self._login_states.get(platform, False):
                logger.info(f"Navigating to {adapter.platform_info.url}")
                await page.goto(adapter.platform_info.url)
                await asyncio.sleep(2)

                is_logged_in = await adapter.check_login_status(page)
                logger.info(f"Login status for {platform}: {is_logged_in}")

                if not is_logged_in:
                    logger.info(f"Platform {platform} not logged in, waiting for login...")
                    is_logged_in = await adapter.wait_for_login(page, timeout=300000)

                    if is_logged_in:
                        await self.browser_manager.save_session(platform)
                        self._login_states[platform] = True
                    else:
                        await self.message_queue.mark_failed(message.message_id, "Login failed or timeout")
                        return
                else:
                    self._login_states[platform] = True

            logger.info(f"Sending message to {platform}: {message.content[:50]}...")
            await adapter.send_message(page, message.content)

            full_response = ""
            logger.info(f"Getting response from {platform}...")
            async for chunk in adapter.get_response(page, message.message_id):
                full_response += chunk

            logger.info(f"Message completed, response length: {len(full_response)}")
            await self.message_queue.mark_completed(message.message_id, full_response)

        except Exception as e:
            logger.error(f"Error processing message {message.message_id}: {e}")
            import traceback
            traceback.print_exc()
            await self.message_queue.mark_failed(message.message_id, str(e))

    async def init_login(self, platform: str) -> Dict[str, Any]:
        adapter = self.adapters.get(platform)
        if not adapter:
            return {"success": False, "error": f"Unknown platform: {platform}"}

        try:
            page = await self._get_or_create_page(platform)
            await page.goto(adapter.platform_info.login_url)
            await asyncio.sleep(2)

            is_logged_in = await adapter.check_login_status(page)
            if is_logged_in:
                self._login_states[platform] = True
                return {"success": True, "status": "already_logged_in", "message": "Already logged in"}

            return {
                "success": True,
                "status": "waiting_for_login",
                "message": "Please login in the browser window",
                "platform": platform,
                "url": adapter.platform_info.login_url,
            }

        except Exception as e:
            logger.error(f"Error initializing login for {platform}: {e}")
            return {"success": False, "error": str(e)}

    async def check_login(self, platform: str) -> Dict[str, Any]:
        adapter = self.adapters.get(platform)
        if not adapter:
            return {"success": False, "error": f"Unknown platform: {platform}"}

        try:
            page = await self._get_or_create_page(platform)
            is_logged_in = await adapter.check_login_status(page)

            if is_logged_in:
                self._login_states[platform] = True
                await self.browser_manager.save_session(platform)

            return {
                "success": True,
                "platform": platform,
                "logged_in": is_logged_in,
            }

        except Exception as e:
            logger.error(f"Error checking login for {platform}: {e}")
            return {"success": False, "error": str(e)}

    async def wait_login(self, platform: str, timeout: int = 300000) -> Dict[str, Any]:
        adapter = self.adapters.get(platform)
        if not adapter:
            return {"success": False, "error": f"Unknown platform: {platform}"}

        try:
            page = await self._get_or_create_page(platform)
            is_logged_in = await adapter.wait_for_login(page, timeout=timeout)

            if is_logged_in:
                self._login_states[platform] = True
                await self.browser_manager.save_session(platform)

            return {
                "success": is_logged_in,
                "platform": platform,
                "logged_in": is_logged_in,
            }

        except Exception as e:
            logger.error(f"Error waiting for login on {platform}: {e}")
            return {"success": False, "error": str(e)}

    def get_supported_platforms(self) -> list:
        return [
            {
                "name": adapter.platform_info.name,
                "display_name": adapter.platform_info.display_name,
                "url": adapter.platform_info.url,
                "description": adapter.platform_info.description,
            }
            for adapter in self.adapters.values()
        ]


def get_message_service() -> MessageService:
    return MessageService()
