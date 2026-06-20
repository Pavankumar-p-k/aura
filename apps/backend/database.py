from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from config import settings
import logging

logger = logging.getLogger(__name__)

engine = create_engine(
    settings.DATABASE_URL,
    # Use pool_pre_ping for production-grade robustness against disconnected connections
    pool_pre_ping=True,
    # Standard settings for high-performance FastAPI usage
    pool_size=10,
    max_overflow=20
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
