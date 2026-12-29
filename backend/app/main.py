from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from .api import router
from .config import FRONTEND_DIST
from .db import init_db
from .errors import install_error_handlers

init_db()

app = FastAPI(title="ClaimBridge", version="2.0.0")
install_error_handlers(app)
app.include_router(router)


@app.get("/{full_path:path}", include_in_schema=False)
def frontend(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("legacy/"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    dist = FRONTEND_DIST.resolve()
    index = dist / "index.html"
    if not index.is_file():
        if not full_path:
            return JSONResponse(
                status_code=503,
                content={"error": {"code": "frontend_not_built", "message": "前端尚未构建", "details": {}}},
            )
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    if full_path:
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist)
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index)
