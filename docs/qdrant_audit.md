# Qdrant Audit

**Date:** 2026-06-21  
**Source:** qdrant_client API calls to localhost:6333  

---

## Collection Summary

| Property | Value |
|----------|-------|
| Collection | aura_resources |
| Status | green |
| Points | 9 |
| Indexed vectors | 0 |
| Segments | 8 |

## Vector Configuration

| Property | Value |
|----------|-------|
| Size | 768 |
| Distance | Cosine |
| Shard number | 1 |
| Replication factor | 1 |
| On-disk payload | true |

## HNSW Configuration

| Property | Value |
|----------|-------|
| m | 16 |
| ef_construct | 100 |
| full_scan_threshold | 10000 |
| on_disk | false |
| indexing_threshold | 20000 |

## Payload Fields (inferred from points)

| Field | Type | Example |
|-------|------|---------|
| resource_id | str | 48940d30-6334-44a2-bdc3-cdd31bbcbc3f |
| chunk_index | int | 7 |
| page_number | int | 8 |
| text_preview | str | "Chapter 7: File Systems..." |
| text | str | "Chapter 7: File Systems..." |
| concept_id | str | c4fbc069-1742-4c71-912d-0e4c8d45291d |
| subject_id | str | 00000000-0000-0000-0000-000000000000 |

## Concept Tag Coverage

| Metric | Value |
|--------|-------|
| Total points | 9 |
| With concept_id | 8 (88.9%) |
| Distinct concept_ids | 3 |
| Untagged | 1 (point 5e58ce52) |

## Gate Result

| Gate | Required | Actual | Status |
|------|----------|--------|--------|
| Vectors | >= 1500 | 9 | **FAIL** |

## Action Required

Vectors are 9/1500. Proceeding to Step 2: Re-process OSTEP textbook.
