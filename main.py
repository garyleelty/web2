import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import uvicorn
from web2api.app import app
from web2api.utils.config import get_settings
from web2api.utils.logger import setup_logger, get_logger

settings = get_settings()
setup_logger()
logger = get_logger()


def main():
    logger.info(f"Starting Web2API server on {settings.server_host}:{settings.server_port}")
    uvicorn.run(
        "web2api.app:app",
        host=settings.server_host,
        port=settings.server_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
