from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

UPSTREAM = os.getenv("ARCTAN_UPSTREAM", "http://127.0.0.1:8000")
TILE_DIR = Path(os.getenv("ARCTAN_TILE_DIR", "data/tiles")).resolve()
ONLINE_TILE_TEMPLATES = {
    "osm": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "topo": "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
}

app = FastAPI(title="ArcTan Python Proxy", version="0.1.0")

_client: httpx.AsyncClient | None = None


@app.on_event("startup")
async def startup() -> None:
    global _client
    _client = httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10.0, read=120.0, write=120.0, pool=120.0),
        limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
        follow_redirects=False,
    )


@app.on_event("shutdown")
async def shutdown() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


@app.get("/proxy/health")
async def proxy_health() -> dict:
    return {
        "ok": True,
        "upstream": UPSTREAM,
        "tile_dir": str(TILE_DIR),
        "tiles_exist": TILE_DIR.is_dir(),
    }


@app.get("/tiles/{z}/{x}/{y}.png")
async def local_tile(z: int, x: int, y: int) -> Response:
    path = TILE_DIR / str(z) / str(x) / f"{y}.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="tile not found")
    return FileResponse(
        path,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=604800, immutable",
        },
    )


@app.get("/online-tiles/{provider}/{z}/{x}/{y}.png")
async def online_tile(provider: str, z: int, x: int, y: int) -> Response:
    if provider not in ONLINE_TILE_TEMPLATES:
        raise HTTPException(status_code=404, detail="unknown provider")
    if _client is None:
        raise HTTPException(status_code=503, detail="proxy client unavailable")

    template = ONLINE_TILE_TEMPLATES[provider]
    url = template.format(z=quote(str(z), safe=""), x=quote(str(x), safe=""), y=quote(str(y), safe=""))
    try:
        upstream_resp = await _client.get(url)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="failed to fetch upstream tile")

    if upstream_resp.status_code != 200:
        raise HTTPException(status_code=upstream_resp.status_code, detail="upstream tile unavailable")

    headers = {
        "Cache-Control": "public, max-age=86400",
        "Content-Type": upstream_resp.headers.get("content-type", "image/png"),
    }
    return Response(content=upstream_resp.content, status_code=200, headers=headers)


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def reverse_proxy(path: str, request: Request) -> Response:
    if _client is None:
        raise HTTPException(status_code=503, detail="proxy client unavailable")

    upstream_url = f"{UPSTREAM.rstrip('/')}/{path}"
    if request.url.query:
        upstream_url += f"?{request.url.query}"

    request_headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length", "accept-encoding"}
    }
    request_headers["X-Forwarded-Proto"] = request.url.scheme
    request_headers["X-Forwarded-Host"] = request.headers.get("host", "")
    request_headers["X-Forwarded-For"] = request.client.host if request.client else ""

    body = await request.body()
    upstream_resp = await _client.request(
        method=request.method,
        url=upstream_url,
        headers=request_headers,
        content=body,
    )

    passthrough_headers = {
        k: v
        for k, v in upstream_resp.headers.items()
        if k.lower() not in {"content-length", "transfer-encoding", "connection", "content-encoding"}
    }

    return StreamingResponse(
        upstream_resp.aiter_bytes(),
        status_code=upstream_resp.status_code,
        headers=passthrough_headers,
        media_type=upstream_resp.headers.get("content-type"),
    )
