from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import create_schema, get_db
from app.core.errors import AppError
from app.modules.auth.router import router as auth_router
from app.modules.bills.router import router as bills_router
from app.modules.meters.router import router as meters_router
from app.modules.ml import service as ml_service
from app.modules.ml.router import router as ml_router

create_schema()

app = FastAPI(
    title="MeterGuard ML API",
    description=(
        "Electricity Bill Predictor & Usage Anomaly Detector backend: "
        "authentication, monthly bill storage, next-month consumption prediction "
        "with bill estimation, and anomaly detection."
    ),
    version="1.0.0",
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(bills_router, prefix="/api/v1")
app.include_router(meters_router, prefix="/api/v1")
app.include_router(ml_router, prefix="/api/v1")


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "code": "validation_error",
            "message": "Invalid request",
            "details": [
                {
                    "field": ".".join(str(p) for p in err.get("loc", []) if p != "body"),
                    "message": err.get("msg", "invalid value"),
                }
                for err in exc.errors()
            ],
        },
    )


@app.get("/")
def root():
    return {
        "service": "MeterGuard ML API",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def root_health(db: Session = Depends(get_db)):
    return ml_service.health(db)
