"""CLI entrypoint for HAL 9000 portable backend (dual HTTP + HTTPS for mobile permissions)."""
from __future__ import annotations

import asyncio

import uvicorn

from .api.server import create_app
from .config import HALConfig, load_config
from .tls import ensure_tls_cert


async def serve_dual(cfg: HALConfig) -> None:
    app = create_app(cfg)
    servers: list[uvicorn.Server] = []

    http_cfg = uvicorn.Config(
        app,
        host=cfg.server.host,
        port=cfg.server.port,
        log_level="info",
        lifespan="on",
    )
    servers.append(uvicorn.Server(http_cfg))

    if cfg.server.https_enabled:
        cert_path, key_path = ensure_tls_cert(cfg.resolve_path(cfg.server.cert_dir))
        https_cfg = uvicorn.Config(
            app,
            host=cfg.server.host,
            port=cfg.server.https_port,
            ssl_certfile=str(cert_path),
            ssl_keyfile=str(key_path),
            log_level="info",
            lifespan="off",  # Lifecycle managed once by the primary server
        )
        servers.append(uvicorn.Server(https_cfg))

    await asyncio.gather(*(s.serve() for s in servers))


def run() -> None:
    cfg = load_config()
    asyncio.run(serve_dual(cfg))


if __name__ == "__main__":
    run()
