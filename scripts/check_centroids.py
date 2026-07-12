import sys, os
sys.path.insert(0, 'apps/backend')
from services.vector_service import VectorService
vs = VectorService()
pts, off = vs.qdrant.scroll('aura_concepts', limit=100)
print(f'{len(pts)} centroids in aura_concepts')
for pt in pts:
    name = pt.payload.get("concept_name", "?")
    cid = pt.payload.get("concept_id", "?")
    print(f'  {pt.id}: {name} ({cid})')
