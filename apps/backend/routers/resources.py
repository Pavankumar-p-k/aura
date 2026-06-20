from fastapi import APIRouter, Depends, UploadFile, File, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session
from typing import List
import uuid
import json
import asyncio
from sse_starlette.sse import EventSourceResponse

from database import get_db
from models import Resource, ProcessingJob, Subject
from services.file_service import FileService
from services.job_manager import JobManager
from services.vector_service import VectorService

router = APIRouter(prefix="/api/resources", tags=["resources"])

@router.post("/upload")
async def upload_resource(
    subject_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    # 1. Verify Subject
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")

    # 2. Save File
    content = await file.read()
    file_service = FileService()
    file_path, sha256, file_size = file_service.save_upload(content, file.filename)

    # 3. Check for duplicates
    existing = db.query(Resource).filter(Resource.sha256 == sha256).first()
    if existing:
        return {"id": existing.id, "status": "ALREADY_EXISTS", "message": "File already exists"}

    # 4. Create Resource Record
    resource = Resource(
        id=uuid.uuid4(),
        file_name=file.filename,
        file_path=file_path,
        mime_type=file.content_type or "application/pdf",
        file_size=file_size,
        sha256=sha256,
        status="UPLOADED",
        subject_id=subject_id
    )
    db.add(resource)
    db.commit()

    # 5. Trigger Background Processing
    job_manager = JobManager(db)
    background_tasks.add_task(job_manager.process_resource, resource.id)

    return {"id": resource.id, "status": "UPLOADED"}

@router.get("")
async def list_resources(db: Session = Depends(get_db)):
    return db.query(Resource).all()

@router.get("/{resource_id}")
async def get_resource(resource_id: uuid.UUID, db: Session = Depends(get_db)):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")
    return resource

@router.get("/{resource_id}/progress")
async def stream_progress(resource_id: uuid.UUID, db: Session = Depends(get_db)):
    """
    SSE endpoint for real-time progress updates.
    """
    async def event_generator():
        while True:
            # We need a new session per loop or refresh the object
            job = db.query(ProcessingJob).filter(ProcessingJob.resource_id == resource_id).order_by(ProcessingJob.started_at.desc()).first()
            if not job:
                yield {"data": json.dumps({"status": "PENDING", "progress": 0})}
            else:
                yield {"data": json.dumps({
                    "status": job.status,
                    "progress": job.progress,
                    "error": job.error_message
                })}
                if job.status in ["COMPLETED", "FAILED"]:
                    break
            
            await asyncio.sleep(1)

    return EventSourceResponse(event_generator())

@router.post("/{resource_id}/retry")
async def retry_resource(
    resource_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")
    
    # Reset to UPLOADED and re-process
    resource.status = "UPLOADED"
    db.commit()
    
    job_manager = JobManager(db)
    background_tasks.add_task(job_manager.process_resource, resource.id)
    
    return {"id": resource.id, "status": "RETRY_SCHEDULED"}

@router.delete("/{resource_id}")
async def delete_resource(resource_id: uuid.UUID, db: Session = Depends(get_db)):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")

    # Delete from Qdrant
    vector_service = VectorService()
    vector_service.delete_by_resource_id(str(resource_id))

    # Delete File
    file_service = FileService()
    file_service.delete_file(resource.file_path)

    # Delete from DB
    db.delete(resource)
    db.commit()

    return {"status": "DELETED"}
