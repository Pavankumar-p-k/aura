# 06 — Competitor Comparison

## vs. ChatPDF

| Feature | ChatPDF | AURA OS |
|---------|---------|---------|
| PDF Upload | Yes, drag-drop | Yes, via Electron |
| RAG Answers | Yes, GPT-4 | Yes, qwen2.5:3b |
| Source Citations | Yes | Yes |
| Multi-PDF | Yes | Yes (per subject) |
| Cost | $15/mo subscription | Free (local models) |
| Answer Quality | GPT-4 (high) | qwen2.5:3b (low-medium) |
| OCR | Built-in | None (PyMuPDF only, fails on image PDFs) |
| Latency | 2-5s | 5-30s (3b model + local) |
| Streaming | Yes | Yes |
| Auth | Email + SSO | None |
| Scale | Cloud, auto-scaling | Single machine |
| Mobile | Yes (web + app) | Desktop only |
| Offline | No | Local-only (not truly offline-frontend) |

## vs. NotebookLM

| Feature | NotebookLM | AURA OS |
|---------|-----------|---------|
| Note Source | Google Docs, PDFs, web URLs | PDF uploads only |
| Audio Overview | Yes (podcast generation) | None |
| Study Guide | Yes (auto-generated) | None |
| Concept Graph | Implicit (topic connections) | Yes (visual React Flow) |
| Spaced Repetition | No | Yes (SM-2) |
| Confusion Detection | No | Basic (threshold-based) |
| API Access | Limited | Full REST API |
| Model | Gemini 2.0 | qwen2.5:3b |
| Cost | Free tier + Google One | Free (own hardware) |

## vs. Perplexity

| Feature | Perplexity | AURA OS |
|---------|-----------|---------|
| Web Search | Yes (real-time) | None |
| Document Search | Upload only | Upload + vector |
| Pro Search | Yes (multi-step) | None |
| Collections | Yes | Subjects |
| Knowledge Graph | No | Yes (beta) |
| Offline | No | Local-only |

## vs. Claude Projects

| Feature | Claude Projects | AURA OS |
|---------|----------------|---------|
| Document Upload | Yes (200K context) | Yes (unlimited chunks) |
| Project Context | 200K tokens | 32K chars limit |
| Model | Claude 3.5 | qwen2.5:3b |
| Code Analysis | Yes (excellent) | No |
| Memory | Per-project (in-context) | SM-2 spaced repetition |
| API | Yes | Yes (REST) |
| Cost | $20/mo | Free hardware |

## Where AURA Wins

1. **Spaced Repetition SM-2:** Unique among competitors. No one else tracks per-concept mastery over time.
2. **Concept Graph:** Visual knowledge graph with AI-extracted dependencies. NotebookLM and ChatPDF have no equivalent.
3. **Confusion Detection:** Threshold-based pattern recognition (3 failures in 7 days) — no competitor does this.
4. **100% Local/Free:** All competitors are cloud-based with subscriptions. AURA runs entirely on local hardware with local models.
5. **Full Customization:** Open source, MIT-adjacent license, all services are REST endpoints.

## Where AURA Loses

1. **Model Quality:** qwen2.5:3b vs GPT-4/Claude 3.5/Gemini 2.0 is not competitive for complex answers.
2. **OCR:** Every competitor handles image-based PDFs. AURA has zero OCR capability.
3. **Mobile/Web:** Desktop-only Electron app. Competitors have mobile apps and web UIs.
4. **Reliability:** Competitors have SLA guarantees. AURA crashes if Ollama is not running, Docker is broken, or hardware is insufficient.
5. **Authentication:** Competitors have multi-user + sharing. AURA has zero auth.
6. **Exam Intelligence:** Competitors like Studyable and Quizlet have dedicated exam features. AURA has the schema but zero implementation.
