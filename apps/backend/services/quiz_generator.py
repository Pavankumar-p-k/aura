"""Phase 6F — Adaptive Quiz Generator

Generates practice questions per concept using the LLM.
Questions adapt to student mastery level.

Types: mcq, short_answer, long_answer
Difficulty: easy (mastery<0.4), medium (0.4-0.7), hard (>0.7)
"""
import uuid, json, logging
from typing import Optional

from database import SessionLocal
from models import Concept, MasteryRecord
from config import settings
import httpx

logger = logging.getLogger(__name__)

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
STUDENT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


class QuizGenerator:
    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    async def generate(
        self,
        concept_id: str,
        student_id: str = "00000000-0000-0000-0000-000000000000",
        question_type: str = "mcq",
        count: int = 5,
        difficulty: Optional[str] = None,
    ) -> dict:
        """Generate adaptive quiz questions for a concept."""
        cid = uuid.UUID(concept_id)
        sid = uuid.UUID(student_id)

        # Look up concept
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        # Determine mastery level
        mr = self.db.query(MasteryRecord).filter(
            MasteryRecord.concept_id == cid,
            MasteryRecord.student_id == sid,
        ).first()
        mastery = mr.score if mr and mr.score is not None else None

        # Auto-detect difficulty from mastery
        if difficulty is None:
            if mastery is None:
                difficulty = "medium"
            elif mastery < 0.4:
                difficulty = "easy"
            elif mastery < 0.7:
                difficulty = "medium"
            else:
                difficulty = "hard"

        domain = "Computer Science"

        # Build prompt
        type_desc = {
            "mcq": "multiple choice questions (4 options each, one correct)",
            "short_answer": "short answer questions (1-2 sentence answers)",
            "long_answer": "long answer questions (paragraph-length answers)",
        }.get(question_type, "multiple choice questions")

        diff_desc = {
            "easy": "Recall basic definitions and facts.",
            "medium": "Apply concepts to scenarios, compare approaches.",
            "hard": "Analyze trade-offs, design solutions, evaluate systems.",
        }.get(difficulty, "medium")

        mastery_str = f"{mastery:.0%}" if mastery else "Unknown"

        include_options = question_type == "mcq"
        options_line = '    "options": ["A) ...", "B) ...", "C) ...", "D) ..."],' if include_options else ""

        prompt = f"""You are creating a quiz for a student studying {domain}.

Topic: {concept.name}
Description: {concept.description or ("Core concept in " + domain)}
Student mastery: {mastery_str} (difficulty: {difficulty})
Question type: {type_desc}

{diff_desc}

Generate {count} {question_type} questions about "{concept.name}".

Return JSON array:
[
  {{
    "id": 1,
    "question": "question text",
{options_line}
    "answer": "correct answer text",
    "explanation": "brief explanation of why this is correct",
    "difficulty": "{difficulty}"
  }}
]"""

        # Call Ollama (try with format=json first, then without)
        questions = None
        for attempt in range(2):
            kwargs = {
                "model": settings.LLM_MODEL,
                "prompt": prompt,
                "options": {"num_predict": 2048},
                "stream": False,
            }
            if attempt == 0:
                kwargs["format"] = "json"

            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    res = await client.post(
                        f"{settings.OLLAMA_BASE_URL}/api/generate",
                        json=kwargs,
                    )
                    res.raise_for_status()
                    data = res.json()
                    raw = data.get("response", "")
                    if attempt == 0:
                        questions = json.loads(raw)
                    else:
                        # Parse JSON from raw text (may have markdown fences)
                        import re
                        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw)
                        if json_match:
                            raw = json_match.group(1)
                        questions = json.loads(raw)
                    if isinstance(questions, list) and len(questions) > 0:
                        break
            except Exception as e:
                logger.warning(f"LLM attempt {attempt+1} failed: {e}")
                questions = None

        if not questions:
            logger.warning("Using fallback questions (LLM unavailable)")
            questions = self._fallback_questions(concept.name, question_type, count, difficulty)

        # Ensure IDs and add metadata
        for i, q in enumerate(questions):
            q["id"] = i + 1
            q["concept_name"] = concept.name
            q["concept_id"] = concept_id
            q["type"] = question_type
            q["difficulty"] = difficulty

        return {
            "concept_id": concept_id,
            "concept_name": concept.name,
            "mastery": round(mastery, 4) if mastery else None,
            "difficulty": difficulty,
            "question_type": question_type,
            "count": len(questions),
            "questions": questions,
        }

    def _fallback_questions(self, concept_name: str, qtype: str, count: int, difficulty: str) -> list:
        """Template questions when LLM is unavailable."""
        templates = {
            "mcq": [
                {
                    "question": f"What is the primary purpose of {concept_name}?",
                    "options": ["A) Memory management", "B) Process coordination", "C) Resource allocation", "D) All of the above"],
                    "answer": "D) All of the above",
                    "explanation": f"{concept_name} is a fundamental OS concept.",
                },
                {
                    "question": f"Which of the following best describes {concept_name}?",
                    "options": ["A) A hardware component", "B) An operating system mechanism", "C) A user application", "D) A network protocol"],
                    "answer": "B) An operating system mechanism",
                    "explanation": f"{concept_name} is implemented at the OS level.",
                },
            ],
            "short_answer": [
                {
                    "question": f"Define {concept_name} in one sentence.",
                    "answer": f"{concept_name} is a mechanism in operating systems that ...",
                    "explanation": "This is a fundamental OS concept.",
                },
            ],
            "long_answer": [
                {
                    "question": f"Explain {concept_name} in detail, including its purpose, mechanism, and trade-offs.",
                    "answer": f"{concept_name} is an OS mechanism that ...",
                    "explanation": "A complete answer covers purpose, mechanism, advantages, and limitations.",
                },
            ],
        }

        questions = templates.get(qtype, templates["mcq"])
        # Repeat to reach count
        result = []
        for i in range(count):
            q = questions[i % len(questions)].copy()
            q["id"] = i + 1
            q["difficulty"] = difficulty
            result.append(q)
        return result

    async def evaluate(self, question: dict, student_answer: str) -> dict:
        """Evaluate a student's answer using the LLM."""
        q_text = question.get("question", "")
        correct = question.get("answer", "")
        q_type = question.get("type", "short_answer")
        q_difficulty = question.get("difficulty", "medium")

        prompt = f"""You are grading a student's answer.

Question ({q_type}, {q_difficulty}):
{q_text}

Correct answer:
{correct}

Student answer:
{student_answer}

Evaluate the student's answer. Return JSON:
{{
    "correct": true/false,
    "score": 0.0-1.0,
    "feedback": "constructive feedback text",
    "hint": "a hint if they got it wrong, empty if correct"
}}"""

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "options": {"num_predict": 512},
                        "format": "json",
                        "stream": False,
                    }
                )
                res.raise_for_status()
                data = res.json()
                result = json.loads(data.get("response", "{}"))
                if "correct" not in result:
                    result["correct"] = student_answer.strip().lower() == correct.strip().lower()
                if "score" not in result:
                    result["score"] = 1.0 if result["correct"] else 0.0
                return result
        except Exception as e:
            logger.error(f"Evaluation failed: {e}")
            is_correct = student_answer.strip().lower() == correct.strip().lower()
            return {
                "correct": is_correct,
                "score": 1.0 if is_correct else 0.0,
                "feedback": "Graded based on exact match (LLM unavailable).",
                "hint": "",
            }
