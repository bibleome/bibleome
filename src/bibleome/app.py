"""FastAPI application factory assembling modular routers and unified multi-language SPA."""

from __future__ import annotations

import os
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .db import BibleomeDB
from .routers import lexicon, oia, passages, scripture, search, system
from .schema import ensure_schema
from .vectors import VectorIndex

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def create_app(db_url: str | None = None, vectors_dir: str | None = None) -> FastAPI:
    app = FastAPI(
        title="Bibleome API",
        version=__version__,
        description="Open-source multilingual computational Bible engine (SQLite + MySQL).",
    )
    db = BibleomeDB(db_url)
    ensure_schema(db)
    app.state.db = db
    app.state.vectors = VectorIndex(vectors_dir)

    app.include_router(system.router)
    app.include_router(scripture.router)
    app.include_router(lexicon.router)
    app.include_router(passages.router)
    app.include_router(search.router)
    app.include_router(oia.router)

    if os.path.isdir(WEB_DIR):
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

        @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
        def serve_spa():
            return FileResponse(os.path.join(WEB_DIR, "index.html"))

    return app


app = create_app()
