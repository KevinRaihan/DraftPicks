from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.endpoints import console, health

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="2.0.0",
    openapi_url=f"{settings.API_V2_STR}/openapi.json",
)

# Set all CORS enabled origins
if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin) for origin in settings.BACKEND_CORS_ORIGINS],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

@app.get("/")
def root():
    return {"message": "Welcome to MLBB Draft Recommender API"}

app.include_router(health.router, tags=["health"])

# The draft console. Backed by the rating engine, shaped around the
# decomposition and its evidence rather than a scalar.
#
# The v1 API was deleted on 2026-09-02. It had four known defects, the console
# called none of it, and its own frontend had already been unmounted - so
# fixing a value function nothing invoked would have bought nothing. The prefix
# stays /api/v2 because renaming a working URL is a cost with no benefit.
app.include_router(console.router, prefix=settings.API_V2_STR, tags=["console"])


