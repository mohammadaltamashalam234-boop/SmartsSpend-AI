import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi import HTTPException

from .config import get_settings, validate_production
from .routers import ai, analytics, auth, budgets, categories, expenses, income, integrations, notifications, profile, reports

settings = get_settings()
validate_production(settings)
logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="SmartSpend AI API",
    version="1.0.0",
    description="AI-based personal expense tracker. Authenticate via **POST /api/auth/login**, "
                "then click *Authorize* and paste the access token (or use the form login).",
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

for r in (auth, profile, categories, income, expenses, budgets, analytics, reports, notifications, ai, integrations):
    app.include_router(r.router)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(x) for x in e["loc"][1:]) or "body", "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Validation failed", "errors": errors})


@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok", "app": settings.app_name}


def mount_frontend(application: FastAPI, dist: Path) -> bool:
    """Serve the built React app (frontend/dist) from the same origin, with SPA fallback.
    API routes, /docs and /openapi.json are registered earlier and therefore win."""
    index = dist / "index.html"
    if not index.is_file():
        return False
    if (dist / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    root = dist.resolve()

    @application.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_file() and root in candidate.parents:  # blocks ../ traversal
            return FileResponse(candidate)
        return FileResponse(index)

    return True


mount_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist")
