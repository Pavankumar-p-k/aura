# 02 — Missing Capabilities

## NOT PRESENT: Autonomous Agents

Zero code exists for autonomous agents. No agent loop, no tool execution, no ReAct/Plan-and-Solve, no browser automation, no email workflows, no coding agents.

**Evidence:** Grep for "agent", "autonomous", "tool", "browser", "email", "code" in all .py and .tsx files — zero matches in non-comment code.

## NOT PRESENT: Planner / Workflow Systems

No planner, no workflow DAG executor, no multi-step task orchestration. GraphService is a single-pass pipeline (extract→deps→save), not a replanning loop.

## NOT PRESENT: OCR Pipeline

No OCR service. The parsing_service.py tries PyMuPDF (text extraction from PDF, not OCR) then Docling (which can OCR via DeepDoc/TableFormer, but requires model downloads). No GLM OCR integration visible. Image-only PDFs will fail at the "Both parsers failed" catch (job_manager.py:59).

## NOT PRESENT: Image Generation / SVG Generation

No image generation or SVG generation code anywhere.

## NOT PRESENT: Multi-User Support

No authentication, no JWT, no session management, no user isolation. `CORS allow_origins=["*"]` in `main.py:67`. No tenant isolation in queries — all memory/search/graph endpoints accept student_id as a query parameter but have no auth validation.

**Evidence:** `routers/memory.py:29` — review_queue takes `student_id: uuid.UUID` as a query parameter with zero authentication. Any client can query any student's data.

## NOT PRESENT: Exam Intelligence

No exam paper analysis pipeline. Tables `ExamPaper`, `Question`, `QuestionConcept`, `ExamTopicFrequency`, `Goal`, `GoalConceptGap` exist in `models.py:305` but have zero routes, zero services, zero tests that use them. They are dead tables with no reading/writing code.

**Evidence:** Grep for ExamPaper, Question, Goal in routers/ — zero results. No endpoints operate on these tables.

## NOT PRESENT: Learning Velocity Prediction

The velocity endpoint (`routers/memory.py:89`) simply counts concept_reviewed events per week for 12 weeks. No prediction, no trend analysis, no forecasting.

## NOT PRESENT: Academic Memory Personalization

The `memory_insight_generator.py` generates two types of insights:
- `review_due`: from MasteryRecord where next_review_at <= now
- `confusion_detected`: from ConfusionPattern where flagged_for_review == True

These are reactive (based on past failures) not predictive. No personalization logic (learning style, career goal, study target adaptation).

## NOT PRESENT: Offline Operation

While claims say "offline-first", the architecture is strictly client-server HTTP. The Electron app calls `http://localhost:8000` endpoints. No service worker, no local caching, no offline queue.

**Evidence:** All fetch() calls in frontend target `http://localhost:8000/...`. No offline fallback logic.

## NOT PRESENT: Mobile / Web Deployment

Single-platform Electron desktop app. No responsive web version, no mobile app.

## NOT PRESENT: Real-time Collaboration

No WebSocket, no shared sessions, no collaborative features.

## NOT PRESENT: Multi-LLM Provider Support

Only Ollama local. No OpenAI, Anthropic, Google integration. The `litellm` import suggests it was planned, but only `ollama/` provider prefix is used.

**Evidence:** `memory_insight_generator.py:116` — `completion(model=f"ollama/{settings.LLM_MODEL}")`. SearchService bypasses LiteLLM entirely and calls Ollama directly.
