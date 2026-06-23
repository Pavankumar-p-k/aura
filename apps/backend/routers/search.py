from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
import uuid
from typing import List, Dict

from database import get_db
from services.search_service import SearchService

router = APIRouter(prefix="/api/search", tags=["search"])

class SearchQuery(BaseModel):
    subject_id: uuid.UUID
    question: str

@router.post("/query")
async def academic_search(query: SearchQuery):
    search_service = SearchService()
    result = await search_service.query(query.question, str(query.subject_id))
    return result

@router.post("/query/stream")
async def academic_search_stream(query: SearchQuery):
    search_service = SearchService()
    return StreamingResponse(
        search_service.query_stream(query.question, str(query.subject_id)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )
