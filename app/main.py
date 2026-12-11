import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from app.config import get_settings
from app.dashboard import build_dashboard_data
from app.db import get_engine, init_db, session_scope


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI Cost Tracker", lifespan=lifespan)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
basic_auth = HTTPBasic(auto_error=False)


def require_auth(credentials: HTTPBasicCredentials | None = Depends(basic_auth)) -> None:
    """HTTP Basic auth, switched on when DASHBOARD_USERNAME is set."""
    settings = get_settings()
    if not settings.dashboard_username:
        return
    ok = credentials is not None and (
        secrets.compare_digest(credentials.username.encode(), settings.dashboard_username.encode())
        & secrets.compare_digest(
            credentials.password.encode(), (settings.dashboard_password or "").encode()
        )
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Basic"},
        )


@app.get("/healthz")
def healthz() -> JSONResponse:
    """Readiness check: the app is up and can reach the database."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})


@app.get("/api/costs/daily", dependencies=[Depends(require_auth)])
def daily_costs(days: int = Query(30, ge=1, le=365)) -> dict:
    today = datetime.now(UTC).date()
    with session_scope() as session:
        return build_dashboard_data(session, today, days, get_settings().daily_budget_usd)


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(require_auth)])
def dashboard(request: Request) -> HTMLResponse:
    today = datetime.now(UTC).date()
    with session_scope() as session:
        data = build_dashboard_data(session, today, 30, get_settings().daily_budget_usd)
    return templates.TemplateResponse(request, "index.html", {"data": data})
