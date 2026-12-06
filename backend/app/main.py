"""
OBATEK FastAPI Application Entry Point
"""
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from contextlib import asynccontextmanager

from .config import settings
from .seed import seed_roles
from .middleware import LoggingMiddleware, register_exception_handlers
from .rate_limit import limiter

logger = logging.getLogger(__name__)

# Import routers
from .api import auth, company, jobs, timesheets, invoices, purchases, inspections, workers, clients, users, payroll, settings as settings_api, sms, time_off, estimates, financials


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    # Tables come from `alembic upgrade head` in start.sh, which runs before the app starts.
    seed_roles()

    # Log bcrypt version for debugging password issues
    try:
        import bcrypt
        logger.info(f"bcrypt version: {bcrypt.__version__}")
    except Exception as e:
        logger.warning(f"Could not detect bcrypt version: {e}")

    # Start SMS reminder scheduler if Twilio is configured
    if settings.TWILIO_ACCOUNT_SID:
        from .services.scheduler import start_scheduler
        start_scheduler()
        logger.info("Twilio configured — SMS scheduler started")

    yield
    # Shutdown: stop scheduler if running
    if settings.TWILIO_ACCOUNT_SID:
        from .services.scheduler import scheduler
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="OBATEK API",
    description="Worker Portal API for timesheet management, invoicing, and job scheduling",
    version="1.0.0",
    lifespan=lifespan,
)

# Register exception handlers
register_exception_handlers(app)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Add middleware
app.add_middleware(LoggingMiddleware)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(company.router, prefix="/api/company", tags=["Company"])
app.include_router(workers.router, prefix="/api/workers", tags=["Workers"])
app.include_router(clients.router, prefix="/api/clients", tags=["Clients"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["Jobs"])
app.include_router(timesheets.router, prefix="/api/timesheets", tags=["Timesheets"])
app.include_router(invoices.router, prefix="/api/invoices", tags=["Invoices"])
app.include_router(purchases.router, prefix="/api/purchases", tags=["Purchase List"])
app.include_router(inspections.router, prefix="/api/inspections", tags=["Inspections"])
app.include_router(users.router, prefix="/api/users", tags=["User Management"])
app.include_router(payroll.router, prefix="/api/payroll", tags=["Payroll"])
app.include_router(settings_api.router, prefix="/api/settings", tags=["Settings"])
app.include_router(sms.router, prefix="/api/sms", tags=["SMS"])
app.include_router(time_off.router, prefix="/api/time-off", tags=["Time Off"])
app.include_router(estimates.router, prefix="/api/estimates", tags=["Estimates"])
app.include_router(financials.router, prefix="/api/financials", tags=["Financials"])


@app.get("/")
def root():
    """Health check endpoint"""
    return {"status": "healthy", "service": "OBATEK API"}


@app.get("/api/health")
def health_check():
    """API health check"""
    return {"status": "ok"}
