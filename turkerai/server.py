"""Build the web application."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import app_routes, chat_routes, model_routes, openai_routes
from .errors import AppError
from .generation import Generations
from .paths import STATIC_DIR, Paths
from .security import Guard, Keys, load_token
from .services import Services

log = logging.getLogger(__name__)


def create_app(paths: Paths, request_exit=lambda: None) -> FastAPI:
    services = Services(paths)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        services.begin()
        yield
        await app.state.generations.close()
        await services.close()

    app = FastAPI(title="Türker AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.services = services
    app.state.generations = Generations(services)
    app.state.previews = {}
    app.state.request_exit = request_exit
    app.state.keys = Keys(load_token(paths.root / "session.key"))
    for module in (chat_routes, model_routes, app_routes, openai_routes):
        app.include_router(module.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    _add_pages(app)
    _add_error_handlers(app)
    app.add_middleware(Guard, keys=app.state.keys)
    return app


def _add_pages(app: FastAPI) -> None:
    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return FileResponse(STATIC_DIR / "icon.png")


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def known(_request: Request, error: AppError):
        return JSONResponse(error.as_dict(), error.status)

    @app.exception_handler(RequestValidationError)
    def invalid(_request: Request, error: RequestValidationError):
        log.info("invalid request: %s", [item["loc"] for item in error.errors()])
        return JSONResponse({"code": "bad_request", "params": {}}, 422)

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception):
        log.error("%s %s", request.method, request.url.path, exc_info=error)
        return JSONResponse({"code": "unexpected", "params": {}}, 500)
