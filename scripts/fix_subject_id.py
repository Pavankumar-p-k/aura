"""Fix Qdrant subject_id to match Postgres"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps', 'backend'))
from qdrant_client import QdrantClient
from config import settings
import uuid

q = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, check_compatibility=False)
pts, _ = q.scroll(collection_name='aura_resources', limit=100, with_payload=True, with_vectors=False)
print(f"Fixing {len(pts)} points...")
for p in pts:
    q.set_payload(
        collection_name='aura_resources',
        payload={'subject_id': '00000000-0000-0000-0000-000000000000'},
        points=[str(p.id)]
    )
print("Done. Verifying...")
pts2, _ = q.scroll(collection_name='aura_resources', limit=5, with_payload=True, with_vectors=False)
for p in pts2:
    sid = p.payload.get('subject_id', '') if p.payload else ''
    pid = str(p.id)[:12]
    print(f"  point={pid} subject_id={sid[:24]}")
