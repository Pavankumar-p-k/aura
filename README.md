# 🧠 AURA OS — Adaptive Understanding & Retrieval Assistant

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-00a393)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB)](https://react.dev/)
[![Electron](https://img.shields.io/badge/Electron-42-47848F)](https://www.electronjs.org/)
[![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-red)](https://qdrant.tech/)
[![Ollama](https://img.shields.io/badge/LLM-Ollama-4a90d9)](https://ollama.ai/)

**A cognitive OS that learns with you — PDF ingestion → semantic search → concept mapping → spaced repetition.**

[Key Features](#-key-features) •
[Architecture](#-architecture) •
[Quick Start](#-quick-start) •
[Screenshots](#-screenshots) •
[Tech Stack](#-tech-stack) •
[Roadmap](#-roadmap)

</div>

---

## ✨ Key Features

### 📄 Intelligent PDF Ingestion
Upload textbooks, papers, and notes. AURA automatically parses, chunks, and indexes them into a vector database for instant retrieval.

```
Upload PDF → PyMuPDF Parse → Semantic Chunking → Ollama Embeddings → Qdrant Index → READY ✅
```

### 🔍 Academic Search (RAG)
Ask questions in natural language. AURA retrieves the most relevant passages and generates accurate, citation-backed answers — refusing to guess when evidence is insufficient.

### 🕸️ Concept Knowledge Graph
Watch your knowledge come alive. AURA extracts concepts from your documents and maps their relationships into an interactive graph — showing prerequisite chains, difficulty levels, and mastery progress.

### 🧠 Spaced Repetition Engine
SM-2 algorithm tracks what you know and what you're forgetting. AURA schedules reviews at optimal intervals and generates nightly insights to keep your knowledge fresh.

### 📊 Performance Benchmarking
Built-in benchmark suite measures load time, frame rate, and memory usage for knowledge graphs of up to 500 nodes and 1200 edges.

---

## 🏗 Architecture

```mermaid
graph TB
    subgraph "Frontend (Electron + React)"
        UI[React UI with React Flow]
        Vite[Vite Dev Server :5173]
    end
    
    subgraph "Backend (FastAPI :8000)"
        API[API Layer]
        RM[Resource Manager]
        SM[Search Service]
        GM[Graph Service]
        MM[Memory Engine]
    end
    
    subgraph "Infrastructure (Docker)"
        PG[(PostgreSQL)]
        QD[(Qdrant Vector DB)]
        RD[(Redis Cache)]
        OL[Ollama LLM]
    end
    
    UI --> API
    API --> RM --> QD & PG
    API --> SM --> QD & OL
    API --> GM --> PG & OL
    API --> MM --> PG & OL
```

**Data Flow:**
1. User uploads PDF via Electron UI
2. Backend parses, chunks, and embeds the document
3. Embeddings stored in Qdrant vector database
4. Concepts extracted via LLM and persisted in PostgreSQL
5. User searches → embeddings query Qdrant → LLM generates answer with citations

---

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- Node.js 20+
- Docker Desktop
- Ollama (or use the Docker image)

### 1. Clone & Install

```bash
# Backend
cd apps/backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Frontend
cd apps/desktop
npm install
```

### 2. Start Infrastructure

```bash
docker compose up -d
```

This starts PostgreSQL, Qdrant, Redis, and Ollama.

### 3. Pull LLM Models

```bash
# Pull embedding model
docker exec aura-ollama ollama pull nomic-embed-text

# Pull LLM for generation
docker exec aura-ollama ollama pull qwen2.5:3b
```

### 4. Run Database Migrations

```bash
cd apps/backend
alembic upgrade head
```

### 5. Start the Backend

```bash
cd apps/backend
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 6. Start the Frontend

```bash
cd apps/desktop
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## 📸 Screenshots

### Academic Search
```
┌─────────────────────────────────────────────────────────┐
│  🔍  What is a process in operating systems?  [Search]  │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  A process is an instance of a running program. It      │
│  includes the program counter, registers, and memory    │
│  space. Process states include running, ready, and      │
│  blocked.                                               │
│                                                         │
│  ── Sources ──                                          │
│  [Source 1] Chapter 2: Processes                        │
│  [Source 2] Chapter 1: Introduction                     │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

### Concept Graph
Interactive knowledge graph with React Flow:
- Color-coded master rings (green > yellow > red)
- Difficulty badges (Lvl 1-5)
- Draggable nodes with animated edges
- Dagre or Grid layout modes

### Memory Dashboard
- Spaced repetition review queue
- Learning velocity chart (12-week history)
- Confusion pattern alerts
- AI-generated memory insights

---

## 🛠 Tech Stack

| Layer | Technology |
|-------|-----------|
| **Frontend** | React 19, TypeScript, React Flow, Vite, Lucide Icons |
| **Desktop** | Electron 42, contextIsolation, preload scripts |
| **Backend** | Python 3.11+, FastAPI, SQLAlchemy 2.0, Pydantic v2 |
| **Vector DB** | Qdrant (768-dim, cosine distance) |
| **LLM** | Ollama (qwen2.5:3b, nomic-embed-text) |
| **Database** | PostgreSQL 16, Redis 7 |
| **Infrastructure** | Docker Compose, Alembic, APScheduler |

---

## 📁 Project Structure

```
aura-os/
├── apps/
│   ├── backend/
│   │   ├── routers/          # API endpoints
│   │   ├── services/         # Business logic
│   │   ├── models.py         # SQLAlchemy ORM models
│   │   ├── database.py       # DB connection
│   │   ├── config.py         # Settings
│   │   ├── main.py           # FastAPI app
│   │   └── tests/            # Pytest test suite
│   └── desktop/
│       ├── src/
│       │   ├── components/   # React components
│       │   ├── App.tsx       # Main app shell
│       │   └── index.css     # Styles
│       ├── main.js           # Electron main process
│       └── package.json
├── docker-compose.yml        # Infrastructure services
└── scripts/                  # Utility scripts
```

---

## 🧪 Running Tests

```bash
cd apps/backend
pytest tests/ -v
```

---

## 🗺 Roadmap

### Phase 1 ✅ — Core Pipeline
- [x] PDF upload & parsing (PyMuPDF + Docling)
- [x] Vector embedding & semantic search
- [x] Concept extraction & knowledge graph
- [x] Basic spaced repetition (SM-2)
- [x] Electron desktop shell

### Phase 2 🔄 — Quality & Scale
- [ ] Dependency reasoning (LLM + algorithm hybrid)
- [ ] Exam intelligence & question generation
- [ ] Cross-document concept merging
- [ ] Batch processing for large PDFs

### Phase 3 🚀 — Advanced
- [ ] SVG teaching engine with concept walkthroughs
- [ ] Multi-modal support (images, code)
- [ ] Collaborative knowledge graphs
- [ ] Personalized curriculum generation

---

## 🤝 Contributing

Contributions are welcome! Please open an issue first to discuss what you'd like to change.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing`)
5. Open a Pull Request

---

## 📄 License

MIT License — see LICENSE for details.

---

<div align="center">
  
**Built with ❤️ for lifelong learners**

[Report Bug](https://github.com/Pavankumar-p-k/aura/issues) • [Request Feature](https://github.com/Pavankumar-p-k/aura/issues)

</div>
