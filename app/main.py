"""FastAPI 应用入口：uvicorn app.main:app"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import config, routes, storage


def create_app() -> FastAPI:
    config.ensure_dirs()
    storage.init_db()
    application = FastAPI(title="DataWorks 批量入湖", version="2.0.0")
    application.mount(
        "/static",
        StaticFiles(directory=str(config.APP_DIR / "static")),
        name="static",
    )
    application.include_router(routes.router)
    return application


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
