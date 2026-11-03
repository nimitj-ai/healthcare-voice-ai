"""
FastAPI application factory.
"""
import structlog
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.config import get_settings
from app.database import engine, Base
import app.models  # noqa: F401
from app.routers import (
    health,
    doctors,
    slots,
    appointments,
    patients,
    calls,
    routing_rules,
    handoff,
    webhooks,
    staff,
)

settings = get_settings()
log = structlog.get_logger()

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle hooks."""
    log.info("healthcare_voice_ai.startup", env=settings.app_env)
    # Create tables if they don't exist (dev only; prod uses Alembic)
    from sqlalchemy import text
    async with engine.begin() as conn:
        chk = await conn.execute(text(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'appointment_slots' AND column_name = 'slot_date';"
        ))
        if not chk.scalar():
            await conn.execute(text("ALTER TABLE appointment_slots ADD COLUMN slot_date DATE;"))
            await conn.execute(text("UPDATE appointment_slots SET slot_date = CAST(slot_start AT TIME ZONE 'Asia/Kolkata' AS DATE) WHERE slot_date IS NULL;"))
            await conn.execute(text("ALTER TABLE appointment_slots ALTER COLUMN slot_date SET NOT NULL;"))

        if settings.app_env == "development":
            await conn.run_sync(Base.metadata.create_all)

        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_slots_doc_date_status ON appointment_slots (doctor_id, slot_date, status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_slots_date_status ON appointment_slots (slot_date, status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_doctors_specialty ON doctors (specialty_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS idx_appointments_slot ON appointments (slot_id);"))
    yield
    log.info("healthcare_voice_ai.shutdown")
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Healthcare Voice AI — API",
        description=(
            "Backend for the bilingual (English + Hindi) AI appointment scheduling system. "
            "Powered by ElevenLabs Conversational AI and Groq."
        ),
        version="1.0.0",
        docs_url="/api/docs" if settings.app_debug else None,
        redoc_url="/api/redoc" if settings.app_debug else None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    # ── Rate limiting ──────────────────────────────────────────
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # ── CORS ──────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Prevent browser from caching dev frontend static files ──
    @app.middleware("http")
    async def add_no_cache_headers(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/app") or request.url.path.endswith((".html", ".js", ".css")):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    # ── Routers ───────────────────────────────────────────────
    prefix = "/api/v1"
    app.include_router(health.router, prefix=prefix, tags=["Health"])
    app.include_router(calls.router, prefix=prefix, tags=["Voice Calls"])
    app.include_router(doctors.router, prefix=prefix, tags=["Doctors"])
    app.include_router(slots.router, prefix=prefix, tags=["Slots"])
    app.include_router(appointments.router, prefix=prefix, tags=["Appointments"])
    app.include_router(patients.router, prefix=prefix, tags=["Patients"])
    app.include_router(routing_rules.router, prefix=prefix, tags=["Routing Rules"])
    app.include_router(handoff.router, prefix=prefix, tags=["Handoff"])
    app.include_router(webhooks.router, prefix=prefix, tags=["Webhooks"])
    app.include_router(staff.router, prefix=prefix, tags=["Staff"])

    from pathlib import Path
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import RedirectResponse

    frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
    if not frontend_dir.exists():
        frontend_dir = Path("/frontend")
    if frontend_dir.exists():
        app.mount("/app", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

        @app.get("/", include_in_schema=False)
        async def root():
            return RedirectResponse(url="/app/")

    @app.exception_handler(Exception)
    async def generic_exception_handler(request, exc):
        log.error("unhandled_exception", exc=str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Please try again."},
        )

    return app


app = create_app()
