"""Benchmark-only control for per-worker sync concurrency."""
from contextlib import asynccontextmanager
import os

from anyio.to_thread import current_default_thread_limiter

from scripts.qa.benchmark_catalog_serving import application


def limited_application():
    app = application()
    if os.environ.get('R08_TRIAL_SKIP_PING') == '1':
        app.state.engine.pool._pre_ping = False
    tokens = int(os.environ.get('R08_TRIAL_THREADS', '40'))
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with original(app) as state:
            current_default_thread_limiter().total_tokens = tokens
            yield state

    app.router.lifespan_context = lifespan
    return app
