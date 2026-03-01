import json
import aiofiles
import os
from pathlib import Path
from typing import Optional, List, Dict, Any
from cryptography.fernet import Fernet
from ..utils.config import get_settings
from ..utils.logger import get_logger
import base64
import hashlib

logger = get_logger()
settings = get_settings()


class SessionManager:
    def __init__(self):
        self.storage_path = Path(settings.session_storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self._fernet: Optional[Fernet] = None

    @property
    def fernet(self) -> Fernet:
        if self._fernet is None:
            key = self._derive_key(settings.encryption_key)
            self._fernet = Fernet(key)
        return self._fernet

    def _derive_key(self, password: str) -> bytes:
        key = hashlib.sha256(password.encode()).digest()
        return base64.urlsafe_b64encode(key)

    def _get_cookie_file(self, platform: str) -> Path:
        return self.storage_path / f"{platform}_cookies.enc"

    async def save_cookies(self, platform: str, cookies: List[Dict[str, Any]]) -> None:
        if not cookies:
            logger.warning(f"No cookies to save for platform: {platform}")
            return

        cookie_file = self._get_cookie_file(platform)
        cookies_json = json.dumps(cookies, ensure_ascii=False)
        encrypted_data = self.fernet.encrypt(cookies_json.encode())

        async with aiofiles.open(cookie_file, "wb") as f:
            await f.write(encrypted_data)

        logger.info(f"Saved {len(cookies)} cookies for platform: {platform}")

    async def load_cookies(self, platform: str) -> Optional[List[Dict[str, Any]]]:
        cookie_file = self._get_cookie_file(platform)

        if not cookie_file.exists():
            logger.debug(f"No cookie file found for platform: {platform}")
            return None

        try:
            async with aiofiles.open(cookie_file, "rb") as f:
                encrypted_data = await f.read()

            decrypted_data = self.fernet.decrypt(encrypted_data)
            cookies = json.loads(decrypted_data.decode())
            logger.info(f"Loaded {len(cookies)} cookies for platform: {platform}")
            return cookies
        except Exception as e:
            logger.error(f"Failed to load cookies for platform {platform}: {e}")
            return None

    async def delete_cookies(self, platform: str) -> None:
        cookie_file = self._get_cookie_file(platform)
        if cookie_file.exists():
            cookie_file.unlink()
            logger.info(f"Deleted cookies for platform: {platform}")

    async def has_session(self, platform: str) -> bool:
        cookie_file = self._get_cookie_file(platform)
        return cookie_file.exists()

    async def check_login_status(self, platform: str, page: Any) -> bool:
        cookies = await self.load_cookies(platform)
        if not cookies:
            return False
        return len(cookies) > 0
