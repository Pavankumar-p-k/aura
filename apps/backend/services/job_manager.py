import uuid
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from qdrant_client.http import models as rest
from models import Resource, ResourceChunk, ProcessingJob
from .parsing_service import ParsingService
from .vector_service import VectorService
from .graph_service import GraphService
from .concept_embedding_service import ConceptEmbeddingService
from config import settings

logger = logging.getLogger(__name__)

class JobManager:
    def __init__(self, db: Session):
        self.db = db
        self.parsing_service = ParsingService()
        self.vector_service = VectorService()

    async def process_resource(self, resource_id: uuid.UUID):
        """
        Main state machine for processing a resource.
        """
        resource = self.db.query(Resource).filter(Resource.id == resource_id).first()
        if not resource:
            return

        # Initialize Job
        job = ProcessingJob(
            id=uuid.uuid4(),
            resource_id=resource_id,
            job_type="INGESTION",
            status="RUNNING",
            progress=0.0,
            started_at=datetime.utcnow()
        )
        self.db.add(job)
        self.db.commit()

        try:
            # Pre-flight Check: Qdrant
            try:
                self.vector_service.qdrant.get_collections()
            except Exception:
                raise Exception("Qdrant is unreachable. Please ensure Docker is running.")

            # 1. Parsing
            self._update_job(job, "PARSING", 10.0)
            pages = []

            # Try PyMuPDF first (fast, reliable), fallback to Docling
            try:
                pages = self.parsing_service.extract_text_fallback(resource.file_path)
            except Exception:
                logger.warning("PyMuPDF failed, trying Docling.")
                try:
                    pages = self.parsing_service.extract_text_with_docling(resource.file_path)
                except Exception:
                    logger.error("Both parsers failed.")
                    raise Exception("Failed to extract text from this document.")

            # 2. Chunking (Simple semantic-lite chunking)
            self._update_job(job, "CHUNKING", 40.0)
            all_chunks = []
            for page in pages:
                text = page['text']
                # 512 token approx (4 characters per token approx)
                chunk_size = 512 * 4
                overlap = 50 * 4
                
                for i in range(0, len(text), chunk_size - overlap):
                    chunk_text = text[i:i + chunk_size]
                    all_chunks.append({
                        "page_number": page['page_number'],
                        "text": chunk_text
                    })

            # 3. Embedding & Storing
            self._update_job(job, "EMBEDDING", 60.0)
            
            if not all_chunks:
                raise Exception("No text could be extracted from this document. It might be an image-only PDF without OCR, or the parser failed.")

            points = []
            db_chunks = []
            
            # Batch embedding (limit to 16 for Ollama stability)
            batch_size = 16
            for i in range(0, len(all_chunks), batch_size):
                batch = all_chunks[i:i + batch_size]
                texts = [c['text'] for c in batch]
                embeddings = await self.vector_service.get_embeddings(texts)
                
                for idx, emb in enumerate(embeddings):
                    chunk_id = uuid.uuid4()
                    chunk_data = batch[idx]
                    
                    # Qdrant Point
                    points.append(rest.PointStruct(
                        id=str(chunk_id),
                        vector=emb,
                        payload={
                            "resource_id": str(resource_id),
                            "subject_id": str(resource.subject_id),
                            "page_number": chunk_data['page_number'],
                            "text_preview": chunk_data['text'][:200],
                            "text": chunk_data['text'],
                            "concept_id": ""
                        }
                    ))
                    
                    # DB Chunk
                    db_chunks.append(ResourceChunk(
                        id=chunk_id,
                        resource_id=resource_id,
                        chunk_index=i + idx,
                        page_number=chunk_data['page_number'],
                        text=chunk_data['text'],
                        embedding_id=str(chunk_id)
                    ))
                
                progress = 60.0 + (i / len(all_chunks)) * 30.0
                self._update_job(job, "EMBEDDING", progress)

            # Bulk Save
            self._update_job(job, "STORING", 90.0)
            if points:
                self.vector_service.upsert_chunks(points)
                self.db.add_all(db_chunks)
                self.db.commit()

            # Semantic routing: assign concept_id to each chunk via centroid search
            self._update_job(job, "SEMANTIC_ROUTING", 95.0)
            if points:
                try:
                    ces = ConceptEmbeddingService(self.db)
                    chunk_data = [
                        {
                            "chunk_id": db_chunks[idx].id,
                            "embedding": points[idx].vector,
                            "text": db_chunks[idx].text,
                        }
                        for idx in range(len(points))
                    ]
                    assigned = ces.batch_route_chunks(chunk_data, str(resource.subject_id))
                    logger.info(f"Semantic routing: {assigned}/{len(chunk_data)} chunks assigned")
                except Exception as sr_e:
                    logger.warning(f"Semantic routing failed (non-critical): {sr_e}")
            
            # Finalize
            resource.status = "READY"
            self._update_job(job, "COMPLETED", 100.0, status="COMPLETED")
            job.completed_at = datetime.utcnow()
            self.db.commit()

            # Auto-trigger graph generation (non-blocking)
            try:
                graph_service = GraphService(self.db)
                await graph_service.generate_graph(resource.subject_id, resource.id)
                logger.info(f"Graph auto-generated for subject {resource.subject_id} from resource {resource_id}")
            except Exception as g_e:
                logger.warning(f"Graph generation failed (non-critical): {g_e}")

        except Exception as e:
            logger.error(f"Job failed for resource {resource_id}: {e}")
            resource.status = "FAILED"
            self._update_job(job, f"FAILED: {str(e)}", job.progress, status="FAILED")
            job.error_message = str(e)
            self.db.commit()

    def _update_job(self, job, message, progress, status="RUNNING"):
        job.status = status
        job.progress = progress
        # We'll use a custom field or log message for detailed stages if needed
        # For now, we update progress and status
        self.db.commit()
