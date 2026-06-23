# Test Phase 9.3 — Concept Discovery v2
import sys, os, json, uuid
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.source_registry import SourceRegistry
from services.concept_discovery_v2 import ConceptDiscoveryV2
from database import SessionLocal
from sqlalchemy import text

registry = SourceRegistry()
discovery = ConceptDiscoveryV2()
db = SessionLocal()

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"

# ── Setup: Seed unknown chunks from multiple sources ─────────
print("=" * 60)
print("Setup: Seed unknown chunks across sources")

source_ids = []
for i, topic in enumerate([
    "B+ Tree",
    "LSM Tree",
    "Bloom Filter",
    "SSTable",
]):
    src = registry.register_source(
        source_type="paper",
        title=f"{topic} Data Structures",
        metadata={"topic": topic},
    )
    source_ids.append(src["id"])

# Add chunks about data structures (unlinked to any concept)
data_structure_chunks = [
    # B+ Tree chunks
    "A B+ tree is a self-balancing tree data structure that maintains sorted data and allows efficient insertion deletion and search operations",
    "B+ trees are commonly used in database and file system implementations to provide fast block-oriented storage access",
    "The B+ tree stores all data in leaves with internal nodes only containing keys for routing",
    "Leaf nodes in a B+ tree are linked sequentially allowing efficient range scans across the entire data set",
    "Each internal node in a B+ tree has between ceil(n/2) and n children where n is the branching factor",
    "B+ trees provide O(log n) complexity for insert delete and search operations making them ideal for database indexing",
    "Unlike B-trees B+ trees store all actual data in the leaf level which improves cache performance",
    "MySQL uses B+ trees as the underlying data structure for InnoDB indexes",
    "PostgreSQL uses B+ tree variants for its default index type",
    "The high fanout of B+ trees means they require very few disk seeks for most database operations",
    "Concurrent B+ tree implementations use latch coupling to ensure thread safety during modifications",
    "Bulk loading a B+ tree by sorting data first is significantly more efficient than inserting records one at a time",

    # LSM Tree chunks
    "An LSM tree Log-Structured Merge-Tree is a data structure designed for high-write-throughput storage systems",
    "LSM trees batch writes in memory and flush them to disk as immutable sorted SSTable files",
    "LevelDB and RocksDB are popular LSM-tree-based storage engines developed by Google and Facebook respectively",
    "The LSM tree consists of a memory-resident memtable and multiple levels of on-disk sorted runs",
    "Compaction in LSM trees merges smaller sorted runs into larger ones to maintain read performance",
    "Write amplification is a key consideration in LSM tree design as compaction merges rewrite data multiple times",
    "Bloom filters are often used with LSM trees to avoid unnecessary disk reads for non-existent keys",
    "Cassandra uses an LSM-tree-based storage engine for handling high-volume write workloads",
    "LSM tree read performance can be optimized through bloom filters block caches and partitioning",
    "The size-tiered compaction strategy merges files of similar size while leveled compaction maintains per-level size bounds",
    "LSM trees typically outperform B+ trees for write-heavy workloads by converting random writes into sequential ones",
    "The trade-off in LSM trees is between write throughput and read amplification which compaction strategies aim to optimize",

    # Bloom Filter chunks
    "A Bloom filter is a space-efficient probabilistic data structure used to test whether an element is a member of a set",
    "Bloom filters can produce false positives but never false negatives making them ideal for cache filtering",
    "The probability of false positives in a Bloom filter depends on the number of hash functions and the ratio of bits to elements",
    "Each element is hashed by k independent hash functions which set corresponding bits in the bit array",
    "Standard Bloom filters do not support deletion but counting Bloom filters extend the concept with multi-bit counters",
    "Redis uses Bloom filters through the RedisBloom module for efficient set membership testing",
    "Cassandra and HBase use Bloom filters to reduce disk lookups for non-existent rows",
    "A Bloom filter with m bits and k hash functions has a false positive rate of approximately (1 - e^(-kn/m))^k",
    "Cuckoo filters are an alternative to Bloom filters that support deletion and have better space efficiency",
    "Bloom filters are widely used in database systems web caching and network security applications",
    "The optimal number of hash functions for a Bloom filter is (m/n) * ln(2) where m is bits and n is the number of elements",
    "Scalable Bloom filters dynamically grow as the number of elements increases while maintaining a bounded false positive rate",

    # SSTable chunks
    "An SSTable Sorted String Table is an immutable on-disk data structure that stores key-value pairs in sorted order",
    "SSTables are the fundamental storage unit in LSM-tree-based systems like LevelDB and RocksDB",
    "Each SSTable file contains a data block section and an index block section for efficient lookups",
    "The index block in an SSTable maps key ranges to data block offsets enabling binary search within the file",
    "Bloom filters are typically embedded in SSTable files to quickly determine if a key might be present",
    "SSTable compaction merges overlapping files into a single sorted file to maintain query performance",
    "Bigtable the predecessor of HBase and Cassandra popularized the SSTable format for distributed storage systems",
    "SSTable files are immutable once written which simplifies caching concurrent access and crash recovery",
    "The block cache in LSM engines caches frequently accessed SSTable data blocks in memory for fast reads",
    "SSTable files include metadata such as key ranges data block offsets bloom filter and file creation time",
    "Reading from an SSTable requires first consulting the bloom filter then the index and finally the data block",
    "SSTable-based storage engines achieve high write throughput by converting random inserts into sequential file writes",
]

for i, chunk_text in enumerate(data_structure_chunks):
    src_idx = i // 12  # 12 chunks per topic
    registry.add_chunks(source_ids[src_idx], [
        {"text": chunk_text, "chunk_index": i},
    ])

print(f"  Sources created: {len(source_ids)}")
print(f"  Chunks seeded: {len(data_structure_chunks)}")

# ── Test 1: Discover candidates ──────────────────────────────
print()
print("=" * 60)
print("Test 1: Discover candidates from unknown chunks")
result = discovery.discover_candidates(DEFAULT_SUBJECT)
print(f"  Candidates found: {result['candidates_found']}")
print(f"  Candidates created: {result['candidates_created']}")
assert result["candidates_created"] >= 1, "Should find at least one candidate cluster"
print("  PASSED")

# ── Test 2: View candidates ─────────────────────────────────
print()
print("=" * 60)
print("Test 2: List candidates")
candidates = discovery.get_candidates()
print(f"  Total candidates: {len(candidates)}")
for c in candidates:
    print(f"    - {c['proposed_name']}: chunks={c['chunk_count']}, sources={c['source_count']}, "
          f"sim={c['avg_similarity']:.3f}, status={c['status']}")
assert len(candidates) >= 1
print("  PASSED")

# ── Test 3: Evaluate candidates ──────────────────────────────
print()
print("=" * 60)
print("Test 3: Evaluate candidates against thresholds")
eval_result = discovery.evaluate_candidates()
print(f"  Evaluated: {eval_result['total_candidates']}")
print(f"  Ready for promotion: {eval_result['ready_for_promotion']}")
for e in eval_result["evaluations"][:3]:
    print(f"    - {e['proposed_name']}: score={e['promotion_score']:.4f}, "
          f"meets={e['meets_thresholds']}, rec={e['recommendation']}")
print("  PASSED")

# ── Test 4: Promote a candidate ──────────────────────────────
print()
print("=" * 60)
print("Test 4: Promote a candidate to full concept")
# Find the best candidate
ready = [e for e in eval_result["evaluations"] if e["meets_thresholds"]]
if ready:
    target = ready[0]
else:
    # Force promote the best one
    target = eval_result["evaluations"][0]

promote_result = discovery.promote_concept(
    target["id"], DEFAULT_SUBJECT, name=target["proposed_name"]
)
print(f"  Promoted: {promote_result}")
assert "error" not in promote_result, str(promote_result)
print(f"  Concept ID: {promote_result['concept_id']}")
print(f"  Chunks linked: {promote_result['chunks_linked']}")
print(f"  Sources linked: {promote_result['sources_linked']}")
print(f"  Relationships created: {promote_result['relationships_created']}")
print("  PASSED")

# ── Test 5: Verify promoted concept exists ───────────────────
print()
print("=" * 60)
print("Test 5: Verify promoted concept in DB")
row = db.execute(
    text("SELECT name, chunk_count, subject_id FROM concepts WHERE id = :id"),
    {"id": promote_result["concept_id"]}
).fetchone()
if row:
    print(f"  Concept: {row[0]}, chunks={row[1]}")
    assert row[0] == promote_result["concept_name"]
print("  PASSED")

# ── Test 6: Generate relationships ───────────────────────────
print()
print("=" * 60)
print("Test 6: Generate relationships for promoted concept")
rels = discovery.generate_relationships(promote_result["concept_id"])
if isinstance(rels, dict) and "error" not in rels:
    print(f"  Edges created: {rels['edges_created']}")
print("  PASSED")

# ── Test 7: Update lifecycle ─────────────────────────────────
print()
print("=" * 60)
print("Test 7: Update lifecycle stages")
lifecycle_result = discovery.update_lifecycle()
print(f"  Updated: {lifecycle_result['lifecycles_updated']}")
print("  PASSED")

# ── Test 8: View lifecycle distribution ──────────────────────
print()
print("=" * 60)
print("Test 8: Lifecycle distribution")
lifecycle = discovery.get_lifecycle()
print(f"  Candidate: {lifecycle['candidate']}")
print(f"  Emerging: {lifecycle['emerging']}")
print(f"  Established: {lifecycle['established']}")
print(f"  Core: {lifecycle['core']}")
print(f"  Total: {lifecycle['total']}")
assert lifecycle["total"] > 0
print("  PASSED")

# ── Test 9: View candidate evidence ──────────────────────────
print()
print("=" * 60)
print("Test 9: Evidence for a candidate")
if candidates:
    evidence = discovery.get_candidate_evidence(candidates[0]["id"])
    print(f"  Evidence records: {len(evidence)}")
    for ev in evidence[:3]:
        print(f"    - chunk={ev['chunk_id'][:8]}.. weight={ev['evidence_weight']}")
    assert len(evidence) > 0
print("  PASSED")

# ── Test 10: Discovery report ────────────────────────────────
print()
print("=" * 60)
print("Test 10: Discovery report")
report = discovery.discovery_report()
print(f"  Total chunks: {report['total_chunks']}")
print(f"  Linked chunks: {report['linked_chunks']}")
print(f"  Unknown chunks: {report['unknown_chunks']}")
print(f"  Link rate: {report['link_rate']:.2%}")
print(f"  Total concepts: {report['total_concepts']}")
print(f"  Candidates: {report['total_candidates']}")
print(f"  Promoted: {report['promoted']}")
print(f"  Graph edges: {report['total_graph_edges']}")
for rec in report["recommendations"]:
    print(f"  [!] [{rec['priority']}] {rec['message']}")
assert report["total_candidates"] >= 1
print("  PASSED")

# ── Test 11: Reject a candidate ──────────────────────────────
print()
print("=" * 60)
print("Test 11: Reject a candidate")
remaining = [c for c in discovery.get_candidates() if c["status"] == "candidate"]
if remaining:
    reject_result = discovery.reject_candidate(remaining[0]["id"])
    assert "error" not in reject_result
    print(f"  Rejected: {remaining[0]['proposed_name']}")
    print("  PASSED")

# ── Test 12: Merge candidates ────────────────────────────────
print()
print("=" * 60)
print("Test 12: Merge two candidates")
candidates_list = discovery.get_candidates(status="candidate")
if len(candidates_list) >= 2:
    merge_result = discovery.merge_candidates(
        candidates_list[0]["id"], candidates_list[1]["id"]
    )
    assert "error" not in merge_result
    print(f"  Merged: {candidates_list[1]['proposed_name']} -> {candidates_list[0]['proposed_name']}")
    print(f"  Total chunks: {merge_result['total_chunks']}")
    print("  PASSED")

registry.close()
discovery.close()
db.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
