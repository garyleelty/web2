from playwright.async_api import async_playwright, Browser, BrowserContext, Page, Playwright
from typing import Optional, Dict, Any
from ..utils.config import get_settings
from ..utils.logger import get_logger
from .session import SessionManager
import asyncio

logger = get_logger()
settings = get_settings()


class BrowserManager:
    _instance: Optional["BrowserManager"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._lock: Optional[asyncio.Lock] = None
        self.playwright: Optional[Playwright] = None
        self.browser: Optional[Browser] = None
        self.contexts: Dict[str, BrowserContext] = {}
        self.session_manager = SessionManager()

    def _ensure_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def initialize(self) -> None:
        async with self._ensure_lock():
            if self.playwright is None:
                logger.info("Initializing Playwright...")
                self.playwright = await async_playwright().start()
                logger.info("Playwright initialized")

    async def get_browser(self, browser_type: str = "chromium") -> Browser:
        await self.initialize()
        if self.browser is None:
            logger.info(f"Launching {browser_type} browser...")
            if browser_type == "firefox":
                self.browser = await self.playwright.firefox.launch(headless=settings.browser_headless)
            elif browser_type == "webkit":
                self.browser = await self.playwright.webkit.launch(headless=settings.browser_headless)
            else:
                self.browser = await self.playwright.chromium.launch(headless=settings.browser_headless)
            logger.info(f"{browser_type} browser launched")
        return self.browser

    async def get_context(self, platform: str, browser_type: str = "chromium") -> BrowserContext:
        if platform in self.contexts:
            return self.contexts[platform]

        browser = await self.get_browser(browser_type)
        cookies = await self.session_manager.load_cookies(platform)

        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )

        if cookies:
            await context.add_cookies(cookies)
            logger.info(f"Loaded {len(cookies)} cookies for platform: {platform}")

        self.contexts[platform] = context
        return context

    async def get_page(self, platform: str, browser_type: str = "chromium") -> Page:
        context = await self.get_context(platform, browser_type)
        page = await context.new_page()
        page.set_default_timeout(settings.browser_timeout)
        return page

    async def save_session(self, platform: str) -> None:
        if platform not in self.contexts:
            return
        context = self.contexts[platform]
        cookies = await context.cookies()
        await self.session_manager.save_cookies(platform, cookies)
        logger.info(f"Saved session for platform: {platform}")

    async def close_context(self, platform: str) -> None:
        if platform in self.contexts:
            await self.contexts[platform].close()
            del self.contexts[platform]
            logger.info(f"Closed context for platform: {platform}")

    async def close(self) -> None:
        for platform in list(self.contexts.keys()):
            await self.save_session(platform)
            await self.close_context(platform)

        if self.browser:
            await self.browser.close()
            self.browser = None

        if self.playwright:
            await self.playwright.stop()
            self.playwright = None

        logger.info("Browser manager closed")

    async def is_logged_in(self, platform: str, page: Page) -> bool:
        return await self.session_manager.check_login_status(platform, page)
