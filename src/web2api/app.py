import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.openapi.docs import get_swagger_ui_html

from .api.routes import messages, auth, chat
from .services.message_service import MessageService
from .utils.config import get_settings
from .utils.logger import setup_logger, get_logger

settings = get_settings()
setup_logger()
logger = get_logger()

message_service = MessageService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Web2API server...")
    await message_service.start()
    logger.info("Web2API server started")

    yield

    logger.info("Stopping Web2API server...")
    await message_service.stop()
    logger.info("Web2API server stopped")


app = FastAPI(
    title="Web2API",
    description="Web AI Chat Interface to OpenAPI Compatible API - 通过浏览器自动化与AI聊天界面交互",
    version="0.1.0",
    docs_url=None,
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(messages.router)
app.include_router(auth.router)
app.include_router(chat.router)


@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui():
    return get_swagger_ui_html(openapi_url=app.openapi_url, title=f"{app.title} - Swagger UI")


@app.get("/", tags=["root"])
async def root():
    return {
        "name": "Web2API",
        "version": "0.1.0",
        "description": "Web AI Chat Interface to OpenAPI Compatible API",
        "docs": "/docs",
        "redoc": "/redoc",
        "openapi": "/openapi.json",
    }


@app.get("/health", tags=["health"])
async def health_check():
    return {"status": "healthy", "queue_size": message_service.message_queue.size}
