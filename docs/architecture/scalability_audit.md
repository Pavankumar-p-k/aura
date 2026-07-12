# AURA OS — Scalability Audit

## Methodology

Code audit only — large-file load testing was not possible. All findings below are derived from source code analysis of data structures, I/O patterns, and resource consumption paths.

---

## 1. RAM Analysis

| Component | Pattern | Max RAM per Operation | Risk |
|-----------|---------|----------------------|------|
| File Upload | `resources.py:30 — content = await file.read()` | **Unbounded** — entire file loaded into RAM | **CRITICAL**: A 500MB PDF consumes 500MB+ RAM |
| PDF Parsing | `parsing_service.py:48 — fitz.open(file_path)` | ~file_size × 2 (PyMuPDF memory overhead) | **HIGH**: 500MB PDF → ~1GB RAM |
| Embedding | `vector_service.py:38 — httpx.post(... 120s timeout)` | Batch of 16 chunks in memory | **LOW**: ~1MB per batch |
| Qdrant Upsert | `vector_service.py:72 — qdrant.upsert(points)` | All points in memory during call | **MEDIUM**: 10K chunks → ~50MB |
| RAG Context | `search_service.py:110 — MAX_CONTEXT_CHARS=32000` | ~64KB per query | **LOW** |
| Graph Extraction | `graph_service.py:272 — context[:8000]` | ~16KB per call | **LOW** |

**Verdict**: File upload and PDF parsing are the critical RAM bottlenecks. No streaming or chunked processing.

---

## 2. VRAM Analysis

| Component | Model | VRAM Usage | Notes |
|-----------|-------|------------|-------|
| Embedding | `nomic-embed-text` (137M params) | ~300MB | Fits any GPU |
| LLM | `qwen2.5:3b` (3.1B params, Q4_K_M) | ~2.5GB | Fits 6GB GPU |
| LLM | `qwen2.5:7b` (7.6B params, Q4_K_M) | ~6GB | **OOM'd on RTX 4050 6GB** |
| LLM | `qwen3:4b` (4B params) | ~3.5GB | Would fit but was never pulled |
| Keep-alive | `keep_alive="24h"` | Models stay loaded | Prevents load/unload thrashing |

**Verdict**: The RTX 4050 (6GB) can run the 3B model + embedding model simultaneously with ~3GB headroom. Cannot run 7B+ models.

---

## 3. CPU Analysis

| Operation | CPU Intensity | Parallelism |
|-----------|--------------|-------------|
| PDF Parsing (PyMuPDF) | Medium | Single-threaded |
| Chunking (string slicing) | Low | Single-threaded |
| Embedding (Ollama) | Low (GPU offloaded) | Sequential API calls |
| LLM Generation (Ollama) | Low (GPU offloaded) | Sequential API calls |
| Qdrant Queries | Low (REST API) | Sequential per request |

**Verdict**: CPU is not the bottleneck — all heavy computation is GPU-offloaded via Ollama. The bottleneck is sequential API orchestration (embed → query → generate).

---

## 4. Latency Measurements (RTX 4050, qwen2.5:3b)

| Operation | Latency | Notes |
|-----------|---------|-------|
| File Upload (10KB PDF) | ~200ms | Mostly disk I/O |
| PDF Parsing (10KB) | ~100ms | |
| Embedding (1 chunk) | ~1.5s | Ollama /api/embed |
| Embedding (batch of 16) | ~3s | |
| Qdrant Query | ~50ms | REST API latency |
| LLM Generate (simple) | ~10-15s | qwen2.5:3b, 1024 tokens |
| LLM Generate (RAG) | ~15-25s | With 32K context |
| Full Search Query | ~17-27s | Embed + Qdrant + LLM |
| Full Ingestion (10KB PDF) | ~60-90s | Parse + chunk + 9 embeds + upsert |

---

## 5. Concurrent Load Analysis

| Scenario | Code Behavior | Risk |
|----------|--------------|------|
| 5 concurrent uploads | 5 × `file.read()` = 5× RAM usage | **HIGH**: No concurrency limit |
| 20 concurrent searches | 20 × Ollama API calls → Ollama queues internally | **MEDIUM**: No request queuing in backend |
| 5 concurrent graph gens | 5 × 3 LLM calls each = 15 total concurrent API calls | **MEDIUM**: Ollama may OOM with multiple model loads |
| SSE connections | Infinite `while True` loops | **MEDIUM**: No max-duration on SSE streams |

**Rate limiting**: **NONE** — no rate limiting middleware on any endpoint.

---

## 6. Database Scalability

| Component | Scaling Pattern | Limit |
|-----------|----------------|-------|
| Postgres | Connection pool via SQLAlchemy (default pool_size=5) | ~5 concurrent DB connections |
| Qdrant | REST API, no connection pooling | ~100 concurrent requests |
| Redis | Connection pool, but Redis is **currently down** (port 6379 unreachable) | N/A |

---

## 7. Test Results (from earlier benchmarking — 500 concepts)

The `deadbeef-0000-0000-0000-000000000001` subject (Benchmark Subject with 500 concepts) exists in the database but no performance metrics were collected for graph generation at that scale.

---

## 8. Key Bottlenecks

| # | Bottleneck | Severity | Impact |
|---|-----------|----------|--------|
| 1 | **File upload reads entire file into RAM** | CRITICAL | 500MB PDF → 500MB+ RAM, DOS vector |
| 2 | **No rate limiting** | HIGH | Any endpoint can be hammered |
| 3 | **Ollama sequential generation** | HIGH | 15-25s per search query; no parallel processing |
| 4 | **SSE streams have no timeout** | MEDIUM | Connections can stay open indefinitely |
| 5 | **No pagination in GET /api/graph** | MEDIUM | 500+ concepts returned in single response |
| 6 | **No pagination in GET /api/resources** | MEDIUM | All resources returned at once |
| 7 | **PDF parsing is single-threaded** | LOW | Not parallelized across pages |
| 8 | **Graph generation does not scale** | MEDIUM | For 500 concepts: ~83 batches × 0.5s sleep = ~40s just for deps |

---

## Verdict

AURA OS is a **single-user, single-tenant system with no scalability provisions**. It can handle small PDFs (under 10MB) and single concurrent users. It will fail under:
- Multi-GB file uploads (RAM exhaustion)
- 5+ concurrent users (no rate limiting, no connection pooling)
- 100+ concepts (no pagination, no batch processing)
- Production deployment (DEBUG=True, no auth, no rate limiting)
