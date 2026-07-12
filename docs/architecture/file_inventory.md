# AURA OS — File Inventory

## Source File Count: 40
- Python: 26
- TypeScript/TSX: 8
- CSS: 1
- HTML: 1
- Migration SQL (Python-based): 3
- Config files: 4

## Full File Tree

```
aura-os/
├── .env
├── .env.example
├── docker-compose.yml
├── .gitignore
│
├── apps/
│   ├── backend/
│   │   ├── main.py                          # FastAPI app entry, health check, cron scheduler
│   │   ├── config.py                        # Settings from env vars
│   │   ├── database.py                      # SQLAlchemy session factory
│   │   ├── models.py                        # All ORM models (16 tables)
│   │   ├── routers/
│   │   │   ├── resources.py                # Upload, list, delete resources + SSE progress
│   │   │   ├── search.py                   # RAG query + streaming endpoints
│   │   │   ├── graph.py                    # Graph CRUD + generate + edge management
│   │   │   ├── memory.py                   # Review queue, insights, events, velocity
│   │   │   └── subjects.py                 # Subject listing
│   │   ├── services/
│   │   │   ├── file_service.py             # File save/delete with SHA-256 dedup
│   │   │   ├── parsing_service.py          # PDF text extraction (PyMuPDF + Docling)
│   │   │   ├── job_manager.py              # Ingestion pipeline: parse → chunk → embed → store
│   │   │   ├── vector_service.py           # Qdrant operations + Ollama embeddings
│   │   │   ├── search_service.py           # RAG pipeline: embed → retrieve → generate
│   │   │   ├── graph_service.py            # Concept extraction + dependency detection
│   │   │   ├── event_logger.py             # Append-only learning events
│   │   │   ├── mastery_computer.py         # SM-2 algorithm + forgetting risk
│   │   │   ├── confusion_detector.py       # Rule-based confusion pattern detection
│   │   │   └── memory_insight_generator.py # Nightly insight generation via LLM
│   │   ├── tests/
│   │   │   ├── test_health.py              # 1 health check test
│   │   │   ├── test_resource_engine.py     # 4 resource tests
│   │   │   ├── test_graph_engine.py        # 1 graph instantiation test
│   │   │   └── test_memory_engine.py       # 10 memory/SM-2 tests
│   │   └── alembic/
│   │       ├── env.py
│   │       └── versions/
│   │           ├── 001_initial.py           # All base tables
│   │           └── 002_add_memory_engine.py # Memory insight tables
│   │
│   ├── desktop/
│   │   ├── package.json
│   │   ├── vite.config.js
│   │   ├── preload.js
│   │   ├── bench_layout.mjs
│   │   └── src/
│   │       ├── index.html
│   │       ├── index.css
│   │       ├── main.tsx
│   │       ├── App.tsx                     # Main layout, tabs, subject selector
│   │       └── components/
│   │           ├── ResourceUpload.tsx      # File upload with progress
│   │           ├── AcademicSearch.tsx      # RAG search UI
│   │           ├── ConceptGraph.tsx        # ReactFlow graph with dagre layout
│   │           ├── ConceptNode.tsx         # Custom ReactFlow node
│   │           ├── MemoryDashboard.tsx     # SM-2 review, insights, velocity
│   │           └── BenchmarkGraph.tsx      # Layout benchmark results
│   │
│   └── ── (no other apps)
│
├── scripts/
│   ├── backfill_qdrant_payloads.py         # One-shot Qdrant payload migration
│   └── reembed_qdrant.py                   # Re-embed chunks into Qdrant from Postgres
│
└── architecture/                            # (this directory — audit output)
```

## Language Breakdown

| Language | Files | Lines (approx) | Percentage |
|----------|-------|----------------|------------|
| Python   | 26    | 3,200          | 65%        |
| TypeScript/TSX | 8 | 1,200          | 20%        |
| CSS       | 1     | 350            | 6%         |
| HTML      | 1     | 25             | <1%        |
| Config/YML/JSON | 4 | 200        | 8%         |

## Dependency Breakdown

### Python (apps/backend/requirements.txt)
- **Web**: `fastapi`, `uvicorn`, `sse-starlette`, `httpx`
- **Database**: `sqlalchemy`, `psycopg2-binary`, `alembic`, `redis`
- **AI/ML**: `litellm`, `qdrant-client`, `pypdf` (PyMuPDF), `docling`
- **Scheduling**: `apscheduler`
- **Utils**: `python-multipart`, `python-dotenv`, `pydantic`

### TypeScript (apps/desktop/package.json)
- **Framework**: `react`, `react-dom`
- **Graph**: `@xyflow/react` (ReactFlow), `dagre`
- **Build**: `vite`
- **Desktop**: `electron`
- **Icons**: `lucide-react`

## Database Schema (16 tables via SQLAlchemy)

| Table | Purpose | Key Fields |
|-------|---------|------------|
| `students` | Users | id, name, email, degree, semester |
| `student_preferences` | Per-user settings | learning_style, study_target, career_goal |
| `subjects` | Academic courses | id, name, student_id, syllabus_text |
| `professors` | Instructors | id, name |
| `professor_subjects` | Many-to-many junction | professor_id, subject_id |
| `resources` | Uploaded files | id, file_name, file_path, sha256, status, subject_id |
| `resource_chunks` | PDF text fragments | id, resource_id, text, embedding_id, page_number |
| `jobs` (processing_jobs) | Background task state | id, resource_id, job_type, status, progress, error |
| `concepts` | Knowledge graph nodes | id, name, description, subject_id, difficulty, mastery_score |
| `concept_dependencies` | Graph edges | id, graph_version_id, from_concept_id, to_concept_id, reason |
| `graph_versions` | Versioned graph snapshots | id, subject_id, version_number, created_by |
| `graph_feedback` | Human correction audit | id, student_id, subject_id, action, before/after_state |
| `learning_events` | Activity log (append-only) | id, student_id, event_type, score, duration, metadata |
| `mastery_records` | SM-2 state per student+concept | id, easiness_factor, interval_days, forgetting_risk, next_review |
| `concept_mastery_snapshots` | Mastery time-series | id, student_id, concept_id, score, timestamp |
| `confusion_patterns` | Flagged struggles | id, student_id, concept_id, consecutive_failures, flagged |
| `memory_insights` | Generated reminders | id, student_id, insight_type, surface_text, shown |
| `exam_papers` | Past exam PDFs (schema only) | id, subject_id, year, file_path |
| `questions` | Exam questions (schema only) | id, paper_id, text, difficulty |
| `question_concepts` | Question-concept junction (schema only) | question_id, concept_id |
| `exam_topic_frequencies` | Topic analysis (schema only) | id, paper_id, concept_id, frequency_count |
| `goals` | Student objectives | id, student_id, type, target_text, deadline |
| `goal_concept_gaps` | Missing concept tracking | goal_id, concept_id |
| `ai_model_runs` | LLM audit trail | id, model_name, task_type, input_hash, timing |
