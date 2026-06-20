from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
import httpx
import redis.asyncio as redis
import logging
from contextlib import asynccontextmanager
from config import settings
from database import get_db

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("aura-backend")

from routers import resources, search, graph, memory

# --- APScheduler setup (nightly memory insight generation) ---
from apscheduler.schedulers.asyncio import AsyncIOScheduler

scheduler = AsyncIOScheduler()

async def nightly_insight_generation():
    """Generate memory insights for all students nightly."""
    from models import Student
    from services.memory_insight_generator import MemoryInsightGenerator
    try:
        db = next(get_db())
        try:
            students = db.query(Student).all()
            for student in students:
                generator = MemoryInsightGenerator(db)
                generator.generate_for_student(student.id)
            logger.info(f"Nightly insight generation completed for {len(students)} students")
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Nightly insight generation failed: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.add_job(nightly_insight_generation, 'cron', hour=2, minute=0, id='nightly_insights')
    scheduler.start()
    logger.info("APScheduler started: nightly insight generation at 02:00")
    yield
    scheduler.shutdown()

app = FastAPI(
    title="AURA OS Backend",
    version=settings.VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
)

app.include_router(resources.router)
app.include_router(search.router)
app.include_router(graph.router)
app.include_router(memory.router)

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict this in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check(db: Session = Depends(get_db)):
    health_status = {
        "status": "healthy",
        "version": settings.VERSION,
        "services": {
            "postgres": "unknown",
            "qdrant": "unknown",
            "redis": "unknown",
            "ollama": "unknown"
        }
    }

    # Check Postgres
    try:
        db.execute(text("SELECT 1"))
        health_status["services"]["postgres"] = "connected"
    except Exception as e:
        logger.error(f"Postgres health check failed: {e}")
        health_status["services"]["postgres"] = "disconnected"
        health_status["status"] = "unhealthy"

    # Check Qdrant
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(f"{settings.QDRANT_URL}/healthz")
            if response.status_code == 200:
                health_status["services"]["qdrant"] = "connected"
            else:
                health_status["services"]["qdrant"] = f"error_{response.status_code}"
    except Exception as e:
        logger.error(f"Qdrant health check failed: {e}")
        health_status["services"]["qdrant"] = "disconnected"
        health_status["status"] = "unhealthy"

    # Check Redis
    try:
        r = redis.from_url(settings.REDIS_URL)
        await r.ping()
        health_status["services"]["redis"] = "connected"
        await r.close()
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        health_status["services"]["redis"] = "disconnected"
        health_status["status"] = "unhealthy"

    # Check Ollama
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                health_status["services"]["ollama"] = "connected"
            else:
                health_status["services"]["ollama"] = f"error_{response.status_code}"
    except Exception as e:
        logger.warn(f"Ollama health check failed (optional service): {e}")
        health_status["services"]["ollama"] = "disconnected"

    return health_status

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
