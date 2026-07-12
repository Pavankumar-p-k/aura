from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
import httpx
import redis.asyncio as redis
import os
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

from routers import (resources, search, graph, memory, subjects, exam, agent, planner, research,
                     evolution, curriculum, reflection, long_term, policy, curriculum_evolution,
                     semester_coach, source_registry, universal_ingestion, concept_discovery_v2,
                      evidence_engine, research_validation, conflict, build_benchmark, effectiveness,
                      outcome_analytics, experiment_platform, policy_learner, meta_learner, learning_warehouse,
                      experiment_expansion,
                      evidence_acquisition,
                      evidence_operations)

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
    # Seed default student if none exists
    try:
        from sqlalchemy import text
        from database import SessionLocal
        db = SessionLocal()
        sid = "00000000-0000-0000-0000-000000000000"
        existing = db.execute(text("SELECT id FROM students WHERE id = :sid"), {"sid": sid}).fetchone()
        if not existing:
            db.execute(text("INSERT INTO students (id, name, email, degree, semester, created_at) VALUES (:id, :name, :email, :degree, 1, NOW())"), {"id": sid, "name": "Default Student", "email": "default@aura.local", "degree": "Engineering"})
            db.commit()
            logger.info(f"Seeded default student: {sid}")
        db.close()
    except Exception as e:
        logger.warning(f"Student seeding skipped: {e}")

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
app.include_router(subjects.router)
app.include_router(exam.router)
app.include_router(agent.router)
app.include_router(planner.router)
app.include_router(research.router)
app.include_router(evolution.router)
app.include_router(curriculum.router)
app.include_router(reflection.router)
app.include_router(long_term.router)
app.include_router(policy.router)
app.include_router(curriculum_evolution.router)
app.include_router(semester_coach.router)
app.include_router(source_registry.router)
app.include_router(universal_ingestion.router)
app.include_router(concept_discovery_v2.router)
app.include_router(evidence_engine.router)
app.include_router(research_validation.router)
app.include_router(conflict.router)
app.include_router(build_benchmark.router)
app.include_router(effectiveness.router)
app.include_router(outcome_analytics.router)
app.include_router(experiment_platform.router)
app.include_router(policy_learner.router)
app.include_router(meta_learner.router)
app.include_router(learning_warehouse.router)
app.include_router(experiment_expansion.router)
app.include_router(evidence_acquisition.router)
app.include_router(evidence_operations.router)

# Setup CORS — restrict in production
ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:4173,file://").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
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
