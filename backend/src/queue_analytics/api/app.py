"""Assemble the guarded loopback app and its isolated local runtime."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from queue_analytics.api.errors import register_handlers
from queue_analytics.api.guard import GuardMiddleware
from queue_analytics.api.routes import routes
from queue_analytics.api.session import session_routes
from queue_analytics.catalog import Catalog
from queue_analytics.service.runner import Runners
from queue_analytics.settings import Settings
from queue_analytics.store.db import Database
from queue_analytics.store.read import ReadModel
from queue_analytics.store.repo import Repository


def create_app(settings: Settings) -> FastAPI:
    database = Database(settings.data_dir / "queue-analytics.db")
    repository = Repository(database)
    catalog = Catalog.load(settings.samples_dir, extra_dir=settings.demo_clips_dir)
    workers = Runners(repository, catalog, settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        database.migrate()
        repository.recover(settings.retention_days)
        workers.uploads.clear()  # uploads are indexed in memory, so files left by a previous process are orphans
        if settings.mode == "demo":
            repository.purge_expired(settings.demo_ttl_seconds, clear_orphans=True)
            workers.purge(force=True)
            workers.keep_tidy()
        try:
            yield
        finally:
            workers.shutdown()

    app = FastAPI(
        title="Smart Checkout Queue Analytics",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )
    app.state.workers = workers
    register_handlers(app)
    app.include_router(session_routes(workers), prefix="/api/v1")
    app.include_router(routes(workers, ReadModel(database)))
    hosts = {f"{host}:{settings.port}" for host in ("127.0.0.1", "localhost", "[::1]")}
    if settings.mode == "demo":
        hosts.add(f"0.0.0.0:{settings.port}")
        hosts.update(settings.allowed_hosts or {"*"})
    allowed_hosts = frozenset(hosts)
    app.add_middleware(
        GuardMiddleware,
        allowed_hosts=allowed_hosts,
        allowed_origins=frozenset(settings.allowed_origins),
        max_upload_bytes=settings.video_limits.max_bytes,
        demo_mode=settings.mode == "demo",
    )
    if settings.static_dir is not None:
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True))
    return app
