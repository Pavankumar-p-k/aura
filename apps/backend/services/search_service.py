import logging
import uuid
import json
import time
from typing import List, Dict, Optional, AsyncGenerator
from sqlalchemy.orm import Session
from .vector_service import VectorService
from config import settings
from database import get_db

logger = logging.getLogger(__name__)

class SearchService:
    def __init__(self):
        self.vector_service = VectorService()

    async def _get_memory_context(self, concept_ids: List[str], student_id: str) -> str:
        """Build personalized memory context from concept_ids.
        Looks up mastery, confusion, and insights for each concept."""
        if not concept_ids or not student_id:
            return ""
        try:
            student_uuid = uuid.UUID(student_id)
            db = next(get_db())
            lines = []
            from models import MasteryRecord, ConfusionPattern, MemoryInsight
            for cid in concept_ids:
                try:
                    uid = uuid.UUID(cid)
                except ValueError:
                    continue
                # Mastery
                mr = db.query(MasteryRecord).filter(
                    MasteryRecord.student_id == student_uuid,
                    MasteryRecord.concept_id == uid
                ).first()
                if mr and mr.total_review_count and mr.total_review_count > 0:
                    lines.append(
                        f"- concept {cid[:12]}: mastery={mr.score:.2f}, "
                        f"interval={mr.interval_days}d, risk={mr.forgetting_risk:.2f}, "
                        f"reviews={mr.total_review_count}"
                    )
                # Confusion
                cp = db.query(ConfusionPattern).filter(
                    ConfusionPattern.student_id == student_uuid,
                    ConfusionPattern.concept_id == uid,
                    ConfusionPattern.flagged_for_review == True
                ).first()
                if cp:
                    lines.append(f"- concept {cid[:12]}: CONFUSION DETECTED ({cp.detected_reason})")
                # Insight
                ins = db.query(MemoryInsight).filter(
                    MemoryInsight.student_id == student_uuid,
                    MemoryInsight.concept_id == uid,
                    MemoryInsight.shown_to_student == False
                ).order_by(MemoryInsight.generated_at.desc()).first()
                if ins:
                    lines.append(f"- concept {cid[:12]}: insight='{ins.surface_text}'")
                    ins.shown_to_student = True
            db.commit()
            db.close()
            if lines:
                result = "[STUDENT MEMORY CONTEXT]\n" + "\n".join(lines)
                if len(result) > 2000:
                    result = result[:2000] + "..."
                return result
            return ""
        except Exception as e:
            logger.debug(f"Memory context lookup failed: {e}")
            return ""

    async def _generate(self, prompt: str) -> str:
        """Call Ollama's raw /api/generate endpoint (bypasses chat template)."""
        import httpx
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                res = await client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "options": {"num_predict": 1024},
                        "keep_alive": "24h",
                        "stream": False
                    }
                )
                res.raise_for_status()
                data = res.json()
                return data.get("response", "")
        except Exception as e:
            logger.error(f"Ollama generate failed: {e}")
            raise

    async def query(self, question: str, subject_id: str) -> Dict:
        """
        Academic Search (RAG) pipeline with memory-aware injection.
        """
        t_start = time.time()

        # 1. Embed Query
        t0 = time.time()
        query_vectors = await self.vector_service.get_embeddings([question])
        query_vector = query_vectors[0]
        t1 = time.time()
        logger.info(f"Embedding: {t1-t0:.2f}s")

        # 2. Retrieve Context
        results = self.vector_service.search_chunks(query_vector, subject_id)
        t2 = time.time()
        logger.info(f"Qdrant search: {t2-t1:.2f}s")
        
        if not results:
            return {
                "answer": "I couldn't find any relevant information in your uploaded resources for this subject.",
                "sources": []
            }

        context_blocks = []
        sources = []
        concept_ids = []
        for i, res in enumerate(results):
            payload = res.payload
            chunk_text = payload.get('text', payload.get('text_preview', ''))
            context_blocks.append(f"[Source {i+1}]: {chunk_text}")
            sources.append({
                "resource_id": payload["resource_id"],
                "page_number": payload["page_number"],
                "text_preview": payload["text_preview"]
            })
            cid = payload.get('concept_id', '')
            if cid and cid.strip():
                concept_ids.append(cid)

        context_text = "\n\n".join(context_blocks)
        MAX_CONTEXT_CHARS = 32000
        if len(context_text) > MAX_CONTEXT_CHARS:
            context_text = context_text[-MAX_CONTEXT_CHARS:]
            context_text = "[Note: context was truncated to fit model limits]\n\n" + context_text

        # 2b. Memory-aware context from student's concept mastery
        memory_context = await self._get_memory_context(list(set(concept_ids)), subject_id)

        # 3. Generate Answer (Ollama raw generate)
        if memory_context:
            prompt = f"""{context_text}

{memory_context}

---

Q: {question}

A: Based on the text above and considering the student's mastery and memory state,"""
        else:
            prompt = f"""{context_text}

---

Q: {question}

A: Based on the text above,"""

        try:
            t3 = time.time()
            answer = await self._generate(prompt)
            t4 = time.time()
            logger.info(f"LLM generation: {t4-t3:.2f}s")
            total = t4 - t_start
            logger.info(f"Total query: {total:.2f}s")

            # Strip common refusal prefixes
            refusal_patterns = [
                "i don't have enough information",
                "i don't have any information",
                "i cannot answer",
                "i'm sorry",
                "i am sorry",
                "based on the provided context",
                "the context provided does not",
                "the context does not",
                "while the context",
            ]
            answer_lower = answer.lower().strip()
            for pattern in refusal_patterns:
                if answer_lower.startswith(pattern):
                    # Remove everything up to and including the first double-newline after the pattern
                    lines = answer.split('\n', 3)
                    if len(lines) > 2:
                        answer = '\n'.join(lines[2:]).strip()
                    break

            return {
                "answer": answer,
                "sources": sources,
                "memory_injected": bool(memory_context)
            }
        except Exception as e:
            logger.error(f"RAG Generation failed: {e}")
            return {
                "answer": "Sorry, I encountered an error while generating your answer. Please check if Ollama is running.",
                "sources": sources,
                "memory_injected": False
            }

    async def query_stream(self, question: str, subject_id: str) -> AsyncGenerator[str, None]:
        """
        Streaming RAG query. Yields SSE-formatted events.
        """
        t_start = time.time()

        query_vectors = await self.vector_service.get_embeddings([question])
        query_vector = query_vectors[0]

        results = self.vector_service.search_chunks(query_vector, subject_id)

        if not results:
            yield 'data: {"type":"answer","content":"No relevant information found."}\n\n'
            yield "data: [DONE]\n\n"
            return

        context_blocks = []
        sources = []
        concept_ids = []
        for i, res in enumerate(results):
            payload = res.payload
            chunk_text = payload.get('text', payload.get('text_preview', ''))
            context_blocks.append(f"[Source {i+1}]: {chunk_text}")
            sources.append({
                "resource_id": payload["resource_id"],
                "page_number": payload["page_number"],
                "text_preview": payload["text_preview"]
            })
            cid = payload.get('concept_id', '')
            if cid and cid.strip():
                concept_ids.append(cid)

        context_text = "\n\n".join(context_blocks)
        MAX_CONTEXT_CHARS = 32000
        if len(context_text) > MAX_CONTEXT_CHARS:
            context_text = context_text[-MAX_CONTEXT_CHARS:]
            context_text = "[Note: context was truncated to fit model limits]\n\n" + context_text

        memory_context = await self._get_memory_context(list(set(concept_ids)), subject_id)
        if memory_context:
            prompt = f"""{context_text}

{memory_context}

---

Q: {question}

A: Based on the text above and considering the student's mastery and memory state,"""
        else:
            prompt = f"""{context_text}

---

Q: {question}

A: Based on the text above,"""

        sources_event = json.dumps({"type": "sources", "data": sources})
        yield f"data: {sources_event}\n\n"

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    f"{settings.OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "options": {"num_predict": 1024},
                        "keep_alive": "24h",
                        "stream": True
                    }
                ) as resp:
                    buffer = ""
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                            chunk = data.get("response", "")
                            if chunk:
                                buffer += chunk
                                token_event = json.dumps({"type": "token", "content": chunk})
                                yield f"data: {token_event}\n\n"
                        except json.JSONDecodeError:
                            continue

            total = time.time() - t_start
            done_event = json.dumps({
                "type": "done",
                "memory_injected": bool(memory_context),
                "total_time_s": round(total, 1)
            })
            yield f"data: {done_event}\n\n"
            logger.info(f"Streaming query completed in {total:.2f}s")
        except Exception as e:
            logger.error(f"Streaming RAG generation failed: {e}")
            yield 'data: {"type":"error","message":"Generation failed. Check Ollama."}\n\n'
        finally:
            yield "data: [DONE]\n\n"
