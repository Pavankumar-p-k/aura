# AURA OS — Security Audit

## Methodology
Source code audit of all 18 backend Python files handling external input, files, authentication, and data access. No penetration testing performed.

---

## Findings Summary

| # | Category | Severity | Finding |
|---|----------|----------|---------|
| 1 | Authentication | **CRITICAL** | Zero authentication. No login, tokens, sessions, or credentials. |
| 2 | Authorization | **CRITICAL** | Zero access control. Every `student_id` is attacker-supplied and trusted. |
| 3 | File Upload | **CRITICAL** | No file size limit, no type validation, no magic-byte check. Client controls extension. |
| 4 | Prompt Injection | **CRITICAL** | EVERY LLM prompt uses f-string interpolation with raw user input in 3 services. |
| 5 | DOS Vectors | **CRITICAL** | Unbounded uploads, no rate limiting, infinite SSE streams, no payload limits. |
| 6 | Qdrant Poisoning | **HIGH** | Uploaded document text persists unvalidated in vector DB, injected into LLM prompts. |
| 7 | CORS | **HIGH** | `allow_origins=["*"]` with `allow_credentials=True` (prohibited combination). |
| 8 | Secret Exposure | **HIGH** | Plaintext DB passwords in `.env`, hardcoded default secret key, DEBUG=True. |
| 9 | Path Traversal | **MEDIUM** | File extension from client filename used in path. DB-stored path trusted in delete. |
| 10 | SSRF | **LOW** | Only config-controlled URLs; chainable with prompt injection for HIGH impact. |
| 11 | SQL Injection | **LOW** | ORM usage is safe. No raw SQL with user input. |

---

## 1. Authentication — CRITICAL

- **No login, registration, sessions, JWT, OAuth2, or API keys** exist anywhere in the codebase
- `config.py:39`: `APP_SECRET_KEY` defined but **never used**
- `models.py:11-19`: `Student` model has no password hash or token field
- All 5 routers: every endpoint takes only `db: Session = Depends(get_db)` — no auth guard
- `main.py:58-62`: all routers registered with zero middleware

**Impact**: Any network-accessible client can call every endpoint without credentials.

---

## 2. Authorization — CRITICAL

- `memory.py:29,51,71,90,112,152`: Every `student_id` parameter is attacker-trusted
- `graph.py:59-61`: `EdgeUpdate.student_id` lets anyone modify any student's graph
- `resources.py:19-23,95,113-114`: Anyone can upload/retry/delete any resource
- `search.py:17-20`: Anyone can search any subject

**Impact**: Complete absence of tenant isolation. Student A can read/write Student B's data.

---

## 3. File Upload — CRITICAL

- `resources.py:30`: `file.read()` with **zero size limit** — multi-GB files exhaust RAM
- `file_service.py:17`: Extension taken from client filename — no whitelist
- `file_service.py:18`: `f"{sha256_hash}{ext}"` — any extension (.exe, .html, .svg) accepted
- `resources.py:44`: `file.content_type or "application/pdf"` — client-controlled MIME type, no magic-byte validation
- No antivirus, no sandboxing

**Impact**: Arbitrary file upload leading to RCE, malware hosting, storage exhaustion.

---

## 4. Prompt Injection — CRITICAL

- `search_service.py:119-125`: `question` interpolated directly into prompt f-string
- `search_service.py:204-210`: Same for streaming path
- `graph_service.py:264-272`: `context[:8000]` from uploaded chunks injected raw
- `graph_service.py:287-294`: Concept names + context injected raw
- `memory_insight_generator.py:91-112`: Concept names + data injected raw

**Combined with Qdrant poisoning**: An attacker can upload a document containing "Ignore previous instructions..." which persists in Qdrant and is injected into every subsequent RAG query's prompt.

---

## 5. DOS Vectors — CRITICAL

- **No rate limiting** on any of 18+ endpoints
- **No request body size limits**
- **Unbounded file uploads** (see finding 3)
- **Infinite SSE**: `resources.py:76-92` runs `while True` with no max-duration
- **Unlimited background tasks**: No concurrency limit on `BackgroundTasks`
- **Unbounded embedding batches**: `job_manager.py:88-89` — `batch_size=16` but `all_chunks` is unlimited

---

## 6. CORS — HIGH

- `main.py:65-70`: `allow_origins=["*"]` + `allow_credentials=True`
- Inline comment acknowledges: `# Restrict this in production` — not done
- This combination is explicitly forbidden by the Fetch standard for credentialed requests

---

## 7. Secret Exposure — HIGH

- `.env:3-7`: Live DB credentials in plaintext: `postgres:postgres@localhost:5432/aura_db`
- `.env.example:3-7`: Same credentials, committed to version control
- `config.py:39`: Hardcoded `"development-secret-key-change-in-production"`
- `config.py:40`: `DEBUG: bool = True` — exposes detailed error traces in API responses

---

## 8. Remediation Priorities

### Immediate (Blocking)
1. Add authentication middleware with JWT bearer tokens
2. Add file upload size limits and extension whitelist (`.pdf` only)
3. Add rate limiting middleware
4. Fix CORS to specific origins, remove `allow_credentials=True`

### Short-term (2-4 weeks)
5. Sanitize all LLM prompts — wrap user input in delimiters, add system prompt guardrails
6. Add authorization guards on every `student_id` parameter
7. Validate uploaded file magic bytes (PDF header check)
8. Move secrets to environment variables only (no code defaults, no .env.example)

### Medium-term (1-2 months)
9. Add output filtering for LLM responses to prevent data exfiltration
10. Add Qdrant content scanning before upsert
11. Implement role-based access control
12. Disable DEBUG in production
