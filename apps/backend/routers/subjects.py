from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from models import Subject

router = APIRouter(prefix="/api/subjects", tags=["subjects"])

@router.get("")
async def list_subjects(db: Session = Depends(get_db)):
    subjects = db.query(Subject).order_by(Subject.name).all()
    return [
        {"id": str(s.id), "name": s.name}
        for s in subjects
    ]
