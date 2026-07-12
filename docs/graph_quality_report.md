# Concept Graph Quality Report

**Date:** 2026-06-21  
**Source:** Live Postgres concept_dependencies + Qdrant concept tags  

---

## Graph Overview

| Metric | Value |
|--------|-------|
| Subject | 00000000-0000-0000-0000-000000000001 |
| Total concepts | 38 |
| Within-subject dependencies | 70 |
| Cross-subject edges | 0 |
| Isolated nodes (0 dependencies) | 9/38 |
| Edge density | 0.050 (70/1406 possible) |
| Duplicate concept names | 0 |

## Concept Quality

### Well-connected (part of dependency graph)

- Problem Solving and Algorithms
- Computational Thinking
- Data Structures and Algorithms
- Linguistic Realization of Algorithms
- Hardware Realizations of Algorithms
- Infrastructure Abstraction Layer: Operating Systems
- High-Level Programming Languages
- Data Management
- Software Engineering
- Models of Computation
- Operating Systems
- Software Engineering Fundamentals
- Algorithms
- Data Structures
- Programming Languages
- Computer Systems Organization
- Computational Thinking and Design Reusability
- Linguistic Realization of Algorithms: Low-Level Programming Languages
- Hardware Realizations of Algorithms: Computer Systems Design
- Algorithm Design and Discovery
- Data Management Systems
- Algorithms and Data Structures
- Programming Language Foundations
- Computer Systems Design
- Process (daf22ca3)
- Thread (f5fcdead)
- Semaphore
- Deadlock

### Isolated (no dependencies)

These concepts exist in the graph but have **zero incoming or outgoing dependency edges**:

- Virtualization
- System Call
- Concurrency
- **Memory Management** (core OS topic, unconnected)
- **Virtual Memory** (core OS topic, unconnected)
- **Scheduling** (core OS topic, unconnected)
- **Segmentation** (core OS topic, unconnected)
- **File Systems** (core OS topic, unconnected)
- **Journaling**

**Impact:** 9/38 isolated concepts means exam topic frequency and centrality analysis will miss these. A concept like "Memory Management" with high exam frequency would get zero centrality score because it's not connected in the graph.

## Chunk Tagging Quality

| Metric | Value |
|--------|-------|
| Qdrant points | 9 |
| Points with concept_id | 8 (89%) |
| Valid concept_ids (exist in DB) | 3 unique |
| Subject_id alignment | Fixed (was mismatched Qdrant=000...001 vs DB=000...000) |

### Tag distribution

| Concept | Chunks tagged |
|---------|--------------|
| Process (11b8643c) | 6 |
| File System (c4fbc069) | 1 |
| Memory Management (bff44bfc) | 1 |
| Untagged | 1 |

### Correctness issues

- "Process" tagged on 6 chunks — some of these chunks discuss paging, virtual memory, and file systems. The tag is based on substring match ("process" appears in most OS text), but the **primary topic** of those chunks may not be "Process".
- The concept_id `11b8643c` (Process) belongs to subject 000...000, but Qdrant points were originally tagged under subject 000...001. The subject_id was fixed but concept_id origin is from a different subject's concept graph.

## Recommendations

1. **Re-run concept extraction on full OSTEP** (not just sample) to generate complete, connected graph
2. **Improve tagging algorithm** — tag with the most specific concept match, not first substring match
3. **Connect isolated concepts** — Memory Management, Virtual Memory, Scheduling, File Systems should have dependency edges to related concepts
4. **Remove generic concepts** — "Models of Computation", "Software Engineering Fundamentals" are not OS-specific and add noise

## Verdict

**PARTIAL PASS.** Concept graph exists (38 concepts, 70 edges, no duplicates) but has significant quality issues: 24% of nodes isolated, cross-subject concept ID mismatch, imprecise chunk tagging.
