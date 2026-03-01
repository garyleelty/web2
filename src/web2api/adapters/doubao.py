from .base import BaseAdapter, PlatformInfo, LoginStatus
from playwright.async_api import Page, Route, Request
from typing import Dict, AsyncGenerator, Optional
from ..utils.logger import get_logger
from ..utils.retry import with_retry
import asyncio
import uuid
import json

logger = get_logger()


class DoubaoAdapter(BaseAdapter):
    platform_info = PlatformInfo(
        name="doubao",
        display_name="豆包",
        url="https://www.doubao.com/chat/",
        login_url="https://www.doubao.com/chat/",
        description="字节跳动旗下的AI助手",
    )

    def __init__(self):
        super().__init__()
        self.response_data = None
        self.response_event = None

    def get_login_selectors(self) -> Dict[str, str]:
        return {
            "login_button": "button:has-text('登录')",
            "logged_in_indicator": "[class*='user-avatar'], [class*='userAvatar'], [class*='avatar'], [data-testid='user-avatar']",
            "chat_input_area": "textarea, [contenteditable='true'], [class*='input']",
            "login_modal": "[class*='login-modal'], [class*='loginModal']",
            "qr_code": "[class*='qr-code'], [class*='qrcode']",
        }

    def get_chat_selectors(self) -> Dict[str, str]:
        return {
            "input_box": "textarea, [contenteditable='true'], [class*='chat-input'] textarea, [class*='input'] textarea",
            "send_button": "button[type='submit'], button:has-text('发送'), [class*='send']",
            "response_area": "[class*='response'], [class*='message'], [class*='answer'], [class*='content']",
            "typing_indicator": "[class*='typing'], [class*='loading'], [class*='generating'], [class*='thinking']",
            "new_chat_button": "button:has-text('新对话'), button:has-text('新建'), [class*='new-chat'], [class*='newChat']",
            "user_message": "[class*='user-message'], [class*='userMessage'], [class*='user']",
            "assistant_message": "[class*='assistant'], [class*='bot'], [class*='ai'], [class*='response']",
        }

    async def check_login_status(self, page: Page) -> bool:
        try:
            current_url = page.url
            logger.info(f"Doubao: Current URL: {current_url}")

            if "login" in current_url.lower():
                logger.info("Doubao: On login page, not logged in")
                return False

            try:
                login_button = await page.query_selector("button:has-text('登录')")
                if login_button:
                    is_visible = await login_button.is_visible()
                    if is_visible:
                        logger.info("Doubao: Login button visible, not logged in")
                        return False
            except Exception:
                pass

            try:
                chat_input = await page.query_selector("textarea, [contenteditable='true']")
                if chat_input:
                    is_visible = await chat_input.is_visible()
                    if is_visible:
                        logger.info("Doubao: Chat input visible, logged in")
                        return True
            except Exception:
                pass

            try:
                avatar = await page.query_selector("[class*='avatar'], [class*='user']")
                if avatar:
                    is_visible = await avatar.is_visible()
                    if is_visible:
                        logger.info("Doubao: Avatar visible, logged in")
                        return True
            except Exception:
                pass

            logger.warning("Doubao: Unable to determine login status")
            return False

        except Exception as e:
            logger.error(f"Doubao: Error checking login status: {e}")
            return False

    async def wait_for_login(self, page: Page, timeout: int = 300000) -> bool:
        logger.info("Doubao: Waiting for user to login...")

        try:
            start_time = asyncio.get_event_loop().time()
            
            while asyncio.get_event_loop().time() - start_time < timeout / 1000:
                is_logged_in = await self.check_login_status(page)
                if is_logged_in:
                    logger.info("Doubao: Login detected")
                    await asyncio.sleep(2)
                    return True
                await asyncio.sleep(2)

            logger.error("Doubao: Login timeout")
            return False

        except asyncio.TimeoutError:
            logger.error("Doubao: Login timeout")
            return False
        except Exception as e:
            logger.error(f"Doubao: Error during login wait: {e}")
            return False

    @with_retry(max_attempts=3, min_wait=1.0, max_wait=5.0)
    async def send_message(self, page: Page, message: str) -> str:
        logger.info(f"Doubao: Sending message: {message[:50]}...")
        message_id = str(uuid.uuid4())

        try:
            input_box = await page.query_selector("textarea")
            if not input_box:
                input_box = await page.query_selector("[contenteditable='true']")
            
            if not input_box:
                raise Exception("Doubao: Input box not found")

            await input_box.click()
            await asyncio.sleep(0.2)

            await input_box.fill("")
            await asyncio.sleep(0.1)
            
            await input_box.fill(message)
            await asyncio.sleep(0.3)

            send_button = await page.query_selector("button[type='submit']")
            if not send_button:
                send_button = await page.query_selector("button:has-text('发送')")
            
            if send_button:
                await send_button.click()
            else:
                await input_box.press("Enter")

            logger.info(f"Doubao: Message sent, id: {message_id}")
            await asyncio.sleep(0.5)
            return message_id

        except Exception as e:
            logger.error(f"Doubao: Error sending message: {e}")
            raise

    async def _handle_response(self, response):
        try:
            url = response.url
            if "/chat" in url or "/message" in url or "/stream" in url or "/completion" in url:
                content_type = response.headers.get("content-type", "")
                if "json" in content_type or "text" in content_type:
                    try:
                        body = await response.text()
                        logger.debug(f"Doubao: Network response from {url}: {body[:200]}...")
                        
                        if body and len(body) > 0:
                            self.response_data = body
                            if self.response_event:
                                self.response_event.set()
                    except Exception as e:
                        logger.debug(f"Doubao: Error reading response body: {e}")
        except Exception as e:
            logger.debug(f"Doubao: Error in response handler: {e}")

    async def get_response(self, page: Page, message_id: str) -> AsyncGenerator[str, None]:
        logger.info(f"Doubao: Getting response for message: {message_id}")

        self.response_data = None
        self.response_event = asyncio.Event()

        page.on("response", self._handle_response)

        try:
            max_wait_time = 30
            start_time = asyncio.get_event_loop().time()
            last_text = ""
            stable_count = 0
            no_change_count = 0

            while True:
                elapsed = asyncio.get_event_loop().time() - start_time
                if elapsed > max_wait_time:
                    logger.warning(f"Doubao: Response timeout after {elapsed:.1f}s")
                    break

                try:
                    if page.is_closed():
                        logger.error("Doubao: Page is closed")
                        break

                    is_generating = False
                    try:
                        generating_selectors = [
                            "[class*='generating']",
                            "[class*='typing']",
                            "[class*='loading']",
                            "[class*='thinking']",
                            "[class*='streaming']",
                            "[class*='writing']",
                        ]
                        for selector in generating_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                is_visible = await elem.is_visible()
                                if is_visible:
                                    is_generating = True
                                    break
                    except Exception:
                        pass

                    ai_response = await page.evaluate("""
                        () => {
                            const chatContainer = document.querySelector('.chat-container, .conversation, main, [role="main"]');
                            if (!chatContainer) return null;
                            
                            const allMessages = chatContainer.querySelectorAll('.message-item, .chat-message, .msg, [class*="message"]');
                            let assistantMessages = [];
                            
                            for (let i = 0; i < allMessages.length; i++) {
                                const msg = allMessages[i];
                                
                                if (msg.classList.contains('user') || 
                                    msg.classList.contains('user-message') ||
                                    msg.getAttribute('data-role') === 'user' ||
                                    msg.querySelector('[class*="user"]')) {
                                    continue;
                                }
                                
                                const text = msg.innerText.trim();
                                
                                if (text && text.length > 0 && 
                                    !text.includes('快速') && 
                                    !text.includes('PPT') && 
                                    !text.includes('分享') && 
                                    !text.includes('免费') && 
                                    !text.includes('超能模式') && 
                                    !text.includes('Beta') && 
                                    !text.includes('图像生成') && 
                                    !text.includes('帮我写作') && 
                                    !text.includes('更多') && 
                                    !text.includes('在此处拖放文件') && 
                                    !text.includes('文件数量') && 
                                    !text.includes('文件类型') && 
                                    !text.includes('pdf, txt, csv') && 
                                    !text.includes('docx, doc') && 
                                    !text.includes('xlsx, xls') && 
                                    !text.includes('pptx, ppt') && 
                                    !text.includes('md, mobi, epub')) {
                                    assistantMessages.push(text);
                                }
                            }
                            
                            if (assistantMessages.length > 0) {
                                return assistantMessages[assistantMessages.length - 1];
                            }
                            
                            return null;
                        }
                    """)

                    if ai_response and len(ai_response) > len(last_text):
                        new_text = ai_response[len(last_text):]
                        if new_text.strip():
                            yield new_text
                            last_text = ai_response
                            stable_count = 0
                            no_change_count = 0
                            logger.debug(f"Doubao: Got text: {new_text[:50]}...")
                    elif ai_response and ai_response == last_text:
                        stable_count += 1
                        if not is_generating:
                            no_change_count += 1

                    if len(last_text) > 0 and not is_generating and no_change_count > 3:
                        logger.info("Doubao: Response complete (no generating, stable)")
                        break

                    if stable_count > 15 and len(last_text) > 0:
                        logger.info("Doubao: Response complete (stable count)")
                        break

                    await asyncio.sleep(0.2)

                except Exception as e:
                    logger.error(f"Doubao: Error getting response: {e}")
                    await asyncio.sleep(0.3)

            if last_text:
                logger.info(f"Doubao: Response completed, length: {len(last_text)}")
            else:
                logger.warning("Doubao: No response text captured")

        finally:
            try:
                page.remove_listener("response", self._handle_response)
            except Exception:
                pass

    async def create_new_chat(self, page: Page) -> None:
        logger.info("Doubao: Creating new chat...")

        try:
            new_chat_selectors = [
                "button:has-text('新对话')",
                "button:has-text('新建对话')",
                "[class*='new-chat']",
                "[class*='newChat']",
                "a:has-text('新对话')",
            ]

            for selector in new_chat_selectors:
                try:
                    button = await page.query_selector(selector)
                    if button:
                        is_visible = await button.is_visible()
                        if is_visible:
                            await button.click()
                            await asyncio.sleep(1.5)
                            logger.info("Doubao: New chat created")
                            return
                except Exception:
                    continue

            await page.reload()
            await asyncio.sleep(2)
            logger.info("Doubao: Page reloaded as fallback")

        except Exception as e:
            logger.error(f"Doubao: Error creating new chat: {e}")
