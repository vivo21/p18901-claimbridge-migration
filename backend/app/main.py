from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI(title="ClaimBridge 初始骨架", version="0.1.0")


@app.get("/api/health")
def health() -> dict[str, object]:
    return {"status": "ok", "schema_version": 0}


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def not_implemented(full_path: str) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={
            "detail": "目标服务尚未实现。请阅读 TASK.md，从数据迁移、REST API 与 React 工作台开始。",
            "path": "/" + full_path,
        },
    )
