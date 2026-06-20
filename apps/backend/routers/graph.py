from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
import uuid
from typing import List, Dict, Optional

from database import get_db
from models import Concept, ConceptDependency, GraphVersion, Subject
from services.graph_service import GraphService

router = APIRouter(prefix="/api/graph", tags=["graph"])

class EdgeUpdate(BaseModel):
    subject_id: uuid.UUID
    student_id: uuid.UUID
    from_concept_id: uuid.UUID
    to_concept_id: uuid.UUID
    action: str # "ADD" or "REMOVE"

@router.get("/{subject_id}")
async def get_graph(subject_id: uuid.UUID, db: Session = Depends(get_db)):
    # Get latest version
    version = db.query(GraphVersion).filter(GraphVersion.subject_id == subject_id).order_by(GraphVersion.version_number.desc()).first()
    if not version:
        return {"nodes": [], "edges": []}

    nodes = db.query(Concept).filter(Concept.subject_id == subject_id).all()
    edges = db.query(ConceptDependency).filter(ConceptDependency.graph_version_id == version.id).all()

    return {
        "version": version.version_number,
        "nodes": [
            {
                "id": str(n.id),
                "name": n.name,
                "description": n.description,
                "difficulty": n.difficulty,
                "mastery": n.mastery_score
            } for n in nodes
        ],
        "edges": [
            {
                "id": str(e.id),
                "source": str(e.from_concept_id),
                "target": str(e.to_concept_id),
                "reason": e.reason,
                "confidence": e.confidence
            } for e in edges
        ]
    }

@router.post("/generate")
async def generate_graph(subject_id: uuid.UUID, resource_id: Optional[uuid.UUID] = None, db: Session = Depends(get_db)):
    graph_service = GraphService(db)
    version = await graph_service.generate_graph(subject_id, resource_id)
    return {"status": "SUCCESS", "version": version.version_number}

@router.post("/edge")
async def update_edge(update: EdgeUpdate, db: Session = Depends(get_db)):
    graph_service = GraphService(db)
    
    # Fetch latest version to modify
    version = db.query(GraphVersion).filter(GraphVersion.subject_id == update.subject_id).order_by(GraphVersion.version_number.desc()).first()
    if not version:
        raise HTTPException(status_code=404, detail="No graph version found")

    before_state = {"action": update.action, "from": str(update.from_concept_id), "to": str(update.to_concept_id)}

    if update.action == "ADD":
        dep = ConceptDependency(
            id=uuid.uuid4(),
            graph_version_id=version.id,
            from_concept_id=update.from_concept_id,
            to_concept_id=update.to_concept_id,
            reason="User manual correction",
            confidence=1.0
        )
        db.add(dep)
    elif update.action == "REMOVE":
        dep = db.query(ConceptDependency).filter(
            ConceptDependency.graph_version_id == version.id,
            ConceptDependency.from_concept_id == update.from_concept_id,
            ConceptDependency.to_concept_id == update.to_concept_id
        ).first()
        if dep:
            db.delete(dep)
    
    db.commit()
    
    # Log feedback for training data
    graph_service.log_feedback(
        update.student_id, 
        update.subject_id, 
        f"MANUAL_{update.action}", 
        before_state, 
        {"status": "applied"}
    )
    
    return {"status": "SUCCESS"}
