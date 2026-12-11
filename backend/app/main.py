"""FastAPI application entrypoint for Gokula MilkFlow."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings, validate_jwt_secret
from app.routers import auth, customer, health, owner, staff


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Fail fast on startup if JWT_SECRET_KEY is missing or a placeholder."""
    settings = get_settings()
    validate_jwt_secret(settings.jwt_secret_key)
    yield


settings = get_settings()

app = FastAPI(
    title="Gokula MilkFlow API",
    version="0.1.0",
    description="Smart Milk Delivery, Tracking, and Billing Management System",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(customer.router)
app.include_router(staff.router)
app.include_router(owner.router)
