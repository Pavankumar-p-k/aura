import logging
import asyncio
import uuid
from typing import List, Dict, Optional
from litellm import completion
from sqlalchemy.orm import Session
from .vector_service import VectorService
from .event_logger import EventLogger
from config import settings
from database import get_db

logger = logging.getLogger(__name__)

class SearchService:
    def __init__(self):
        self.vector_service = VectorService()

    async def _inject_memory_context(self, question: str, subject_id: str) -> Optional[str]:
        """Query memory_insights with 50ms hard timeout. Returns surface_text or None."""
        try:
            async def _lookup():
                from models import MemoryInsight
                logger = EventLogger(next(get_db()))
                concept_id = await logger.resolve_concept_id(question, subject_id)
                if not concept_id:
                    return None
                db = next(get_db())
                try:
                    insight = db.query(MemoryInsight).filter(
                        MemoryInsight.concept_id == concept_id,
                        MemoryInsight.shown_to_student == False,
                    ).order_by(MemoryInsight.generated_at.desc()).first()
                    if insight:
                        insight.shown_to_student = True
                        db.commit()
                        return insight.surface_text
                    return None
                finally:
                    db.close()

            return await asyncio.wait_for(_lookup(), timeout=0.05)
        except asyncio.TimeoutError:
            logger.debug("Memory injection timed out (<50ms)")
            return None
        except Exception as e:
            logger.debug(f"Memory injection failed (non-critical): {e}")
            return None

    async def query(self, question: str, subject_id: str) -> Dict:
        """
        Academic Search (RAG) pipeline with memory-aware injection.
        """
        # 1. Embed Query
        query_vectors = await self.vector_service.get_embeddings([question])
        query_vector = query_vectors[0]

        # 2. Retrieve Context
        results = self.vector_service.search_chunks(query_vector, subject_id)
        
        if not results:
            return {
                "answer": "I couldn't find any relevant information in your uploaded resources for this subject.",
                "sources": []
            }

        context_blocks = []
        sources = []
        for i, res in enumerate(results):
            payload = res.payload
            context_blocks.append(f"[Source {i+1}]: {payload['text_preview']}...")
            sources.append({
                "resource_id": payload["resource_id"],
                "page_number": payload["page_number"],
                "text_preview": payload["text_preview"]
            })

        context_text = "\n\n".join(context_blocks)

        # 2b. Memory-aware injection (50ms hard timeout, silent fallback)
        memory_context = await self._inject_memory_context(question, subject_id)

        # 3. Generate Answer (LiteLLM -> Ollama)
        prompt = f"""
        You are AURA OS, an advanced Academic Research Assistant.
        Use the provided context to answer the student's question accurately and concisely.
        
        CONTEXT:
        {context_text}
        
        QUESTION:
        {question}
        """

        if memory_context:
            prompt += f"""
        STUDENT CONTEXT:
        {memory_context}
        """

        prompt += """
        RULES:
        1. Only use the provided context. 
        2. If the answer is not in the context, say "I don't have enough information in your resources to answer this."
        3. Cite your sources using [Source 1], [Source 2], etc.
        4. Maintain high academic rigor.
        """

        try:
            response = completion(
                model=f"ollama/{settings.LLM_MODEL}",
                messages=[{"role": "user", "content": prompt}],
                api_base=settings.OLLAMA_BASE_URL
            )
            answer = response.choices[0].message.content

            return {
                "answer": answer,
                "sources": sources,
                "memory_injected": memory_context is not None
            }
        except Exception as e:
            logger.error(f"RAG Generation failed: {e}")
            return {
                "answer": "Sorry, I encountered an error while generating your answer. Please check if Ollama is running.",
                "sources": sources,
                "memory_injected": False
            }
