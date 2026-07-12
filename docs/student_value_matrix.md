# AURA OS — STUDENT VALUE AUDIT

**Inputs:** `verification_report.md`, `roadmap_v3.md`, `productization_plan.md`
**Method:** Map each student problem to verified working systems only. No future features. No agents.

---

## TOP 25 STUDENT PROBLEMS

| # | Problem | Can AURA solve today? | Missing | Effort | User Value | Revenue Impact | ROI Score |
|---|---------|----------------------|---------|--------|------------|----------------|-----------|
| 1 | "I have an exam in 3 days, what should I study?" | PARTIAL — RAG can answer questions, but no exam-focused prioritization | Exam frequency analysis, topic clustering, time-based study plan | 16h | 10/10 | 9/10 | **5.6** |
| 2 | "I have 10 previous year papers, find patterns" | NO — ExamPaper/Question tables exist but zero endpoints | Paper upload + analysis pipeline, frequency counting, trend detection | 24h | 10/10 | 9/10 | **3.8** |
| 3 | "I don't understand this concept" | YES — RAG returns explanation with citations from textbooks | Nothing — works now | 0h | 9/10 | 8/10 | **∞** |
| 4 | "What are the most important topics in this subject?" | PARTIAL — Graph shows concepts but no importance ranking | Frequency analysis, exam co-occurrence, difficulty-weighted ranking | 12h | 9/10 | 8/10 | **6.0** |
| 5 | "I forgot what I studied last month" | PARTIAL — SM-2 exists but no data, MemoryDashboard broken | Fix FK bug, wire up memory, fix frontend crash | 4h | 9/10 | 7/10 | **15.8** |
| 6 | "Generate revision notes for Unit 2" | PARTIAL — RAG can answer, but no note generation pipeline | Note templating, chunk compilation, format output (PDF/markdown) | 16h | 8/10 | 8/10 | **4.0** |
| 7 | "Quiz me on deadlocks" | PARTIAL — RAG can generate questions, but no structured quiz system | Quiz generator, answer validation, scoring, progress tracking | 16h | 8/10 | 7/10 | **3.5** |
| 8 | "What are my weak topics?" | PARTIAL — SM-2 tracks mastery, but no dashboard visualization | Wire up MemoryDashboard with real data, add weak-topic aggregation | 8h | 8/10 | 8/10 | **8.0** |
| 9 | "Create a study schedule for next week" | NO — No scheduling logic | Calendar integration, spaced repetition + exam deadline planner | 20h | 7/10 | 8/10 | **2.8** |
| 10 | "I need these 5 topics explained simply" | YES — 5 RAG queries works now | Nothing — works now | 0h | 8/10 | 6/10 | **∞** |
| 11 | "Compare these two concepts" | YES — RAG with comparison prompt works | Nothing — works now | 0h | 7/10 | 6/10 | **∞** |
| 12 | "What questions were asked about scheduling?" | PARTIAL — RAG searches content, but no exam-question-specific retrieval | Q&A extraction from past papers, separate question index | 24h | 7/10 | 7/10 | **2.0** |
| 13 | "Draw a diagram of the OS memory layout" | NO — No diagram/svg generation | SVG pipeline, concept-to-diagram mapping, Mermaid integration | 16h | 8/10 | 6/10 | **3.0** |
| 14 | "Summarize this chapter in 5 bullet points" | YES — RAG with summary prompt works | Nothing — works now | 0h | 7/10 | 5/10 | **∞** |
| 15 | "Which topics appear every year?" | NO — Requires exam paper analysis | Exam upload, topic extraction, frequency aggregation, trend line | 24h | 9/10 | 8/10 | **3.0** |
| 16 | "What should I review today?" | YES — SM-2 review queue exists, just needs data | Fix FK bug, seed student records, populate mastery_records | 4h | 8/10 | 7/10 | **14.0** |
| 17 | "Estimate my exam score" | NO — No prediction model | Mastery → score mapping, past performance correlation | 12h | 6/10 | 8/10 | **4.0** |
| 18 | "Find the explanation of X across all my textbooks" | YES — Subject-scoped RAG search works | Nothing — works now | 0h | 6/10 | 5/10 | **∞** |
| 19 | "I don't have internet, does this work?" | YES — All local, no cloud dependency | Nothing — works now | 0h | 8/10 | 7/10 | **∞** |
| 20 | "Export my notes as PDF" | PARTIAL — Content exists but no export endpoint | PDF generation endpoint, formatting, download | 8h | 7/10 | 5/10 | **4.4** |
| 21 | "Track how much I studied this week" | YES — Velocity endpoint works, returns weekly counts | Nothing — works now (returns zeroes, fix FK to populate) | 2h | 6/10 | 5/10 | **15.0** |
| 22 | "Are there diagrams in my textbook about this?" | NO — Only text search, no image extraction | Image extract from PDFs, store + index separately | 16h | 5/10 | 4/10 | **1.3** |
| 23 | "Show me the concept graph for this chapter" | YES — Graph endpoint returns nodes (edges need fixing) | Fix dependency detection prompt, verify edges | 8h | 7/10 | 5/10 | **4.4** |
| 24 | "This PDF is scanned, I can't copy text" | NO — No OCR pipeline | Add Tesseract/docTR integration, image preprocessing | 20h | 8/10 | 6/10 | **2.4** |
| 25 | "I have 5 textbooks for one subject, merge them" | PARTIAL — Multiple PDFs can be uploaded to same subject | Chunk deduplication, cross-book concept merging | 12h | 5/10 | 4/10 | **1.7** |

---

## IMMEDIATE HIGH-VALUE (0h effort, works now)

| Problem | How AURA solves it |
|---------|-------------------|
| "I don't understand this concept" | `POST /api/search/query` with subject_id + question → returns textbook-grounded explanation |
| "Explain these 5 topics" | 5 sequential RAG queries, same endpoint |
| "Compare concept A vs B" | Prompt: "Compare virtual memory and paging" → both retrieved from Qdrant |
| "Summarize chapter X" | Prompt: "Summarize Chapter 5: Virtual Memory" → returns condensed version |
| "Find X across all my books" | Subject-scoped search hits all chunks in that subject |
| "Does this work without internet?" | Entire stack runs on localhost with local Ollama model |

**These are currently shipped features that require no engineering.**

---

## WEEK 1 PRIORITY (4-8h fixes, 8-10 user value)

| Problem | Fix | Hours | Score |
|---------|-----|-------|-------|
| "I forgot what I studied" | Fix FK bug → seed student → populate mastery_records → MemoryDashboard loads real data | 4 | 15.8 |
| "What should I review today?" | Same fix — review queue populated through SM-2 | 4 | 14.0 |
| "Track my study time" | Fix FK → velocity endpoint returns real data | 2 | 15.0 |
| "What are my weak topics?" | Wire up confusion detection + MemoryDashboard weak-topic view | 8 | 8.0 |

**Total:** ~18 hours to make the entire Memory system real for a single student.

---

## PRIORITY ORDER (by ROI score)

| Rank | Problem | Effort | Value × Revenue | Score |
|------|---------|--------|-----------------|-------|
| 1 | "I don't understand this concept" | 0h | 72 | ∞ |
| 2 | "I need these 5 topics explained simply" | 0h | 48 | ∞ |
| 3 | "Compare these two concepts" | 0h | 42 | ∞ |
| 4 | "Summarize this chapter" | 0h | 35 | ∞ |
| 5 | "Find X across all my textbooks" | 0h | 30 | ∞ |
| 6 | "Does this work without internet?" | 0h | 56 | ∞ |
| 7 | "I forgot what I studied last month" | 4h | 63 | 15.8 |
| 8 | "Track how much I studied this week" | 2h | 30 | 15.0 |
| 9 | "What should I review today?" | 4h | 56 | 14.0 |
| 10 | "What are my weak topics?" | 8h | 64 | 8.0 |
| 11 | "What are the most important topics?" | 12h | 72 | 6.0 |
| 12 | "I have an exam in 3 days" | 16h | 90 | 5.6 |
| 13 | "Generate revision notes for Unit 2" | 16h | 64 | 4.0 |
| 14 | "Export my notes as PDF" | 8h | 35 | 4.4 |
| 15 | "Show me the concept graph" | 8h | 35 | 4.4 |
| 16 | "Estimate my exam score" | 12h | 48 | 4.0 |
| 17 | "Quiz me on deadlocks" | 16h | 56 | 3.5 |
| 18 | "I have 10 previous year papers" | 24h | 90 | 3.8 |
| 19 | "Draw a diagram" | 16h | 48 | 3.0 |
| 20 | "Which topics appear every year?" | 24h | 72 | 3.0 |
| 21 | "Create a study schedule" | 20h | 56 | 2.8 |
| 22 | "This PDF is scanned" | 20h | 48 | 2.4 |
| 23 | "What questions were asked about X?" | 24h | 49 | 2.0 |
| 24 | "I have 5 textbooks, merge them" | 12h | 20 | 1.7 |
| 25 | "Are there diagrams in my PDF?" | 16h | 20 | 1.3 |

---

## THE STRATEGIC SHORTLIST

### Tier 1: Zero Effort (ship today)
RAG search with qwen2.5:7b already answers concept questions, comparisons, summaries, and cross-book lookups. This is the product. Students can upload textbooks and ask questions right now.

### Tier 2: Fix Memory (18h)
The SM-2 engine is implemented and tested. The only thing blocking it is:
1. FK violation on event logging (`event_logger.py` student_id check)
2. Dead `resolve_concept_id` (hardcoded return None)
3. MemoryDashboard `studentId` undefined crash
4. No seed student record

Fix these 4 bugs and the entire academic memory system becomes real. This is the highest-ROI engineering investment.

### Tier 3: Exam Intelligence (40h)
The schema (`ExamPaper`, `Question`, `QuestionConcept`, `ExamTopicFrequency`) exists but is dead — zero endpoints. Building:
- `POST /api/exams/upload` (reuse parsing)
- `POST /api/exams/analyze` (LLM extracts questions → maps to concepts)
- `GET /api/exams/topics/frequency` (which concepts appear most)

This is the feature that differentiates AURA from ChatPDF/NotebookLM.

### Tier 4: Graph Quality (8h)
Fix dependency detection prompt → get edges working → verify on real subject content. Without edges, the graph is a disconnected list of nodes.

---

## VERDICT

**What AURA should build next (in order):**

| Step | What | Hours | Impact |
|------|------|-------|--------|
| 1 | RAG search (already works) | 0 | Student can ask any question about uploaded books |
| 2 | Fix Memory bugs | 18 | Student gets daily review queue, weak topic detection, learning velocity |
| 3 | Exam Intelligence | 40 | Student gets past paper analysis, topic frequency, predicted questions |
| 4 | Fix Graph edges | 8 | Student sees connected knowledge graph with prerequisite relationships |
| 5 | Export + Notes | 16 | Student can export revision notes as PDF |

**Total: 82 hours** to go from working RAG to a complete student study platform with spaced repetition, exam analysis, concept maps, and note export.

Do not build agents. Do not build image generation. Do not build browser automation. These add zero value until the core student workflow is complete.
