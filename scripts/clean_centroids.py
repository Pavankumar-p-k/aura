import sys, os
sys.path.insert(0, 'apps/backend')
from services.vector_service import VectorService
vs = VectorService()

# Delete centroids for deleted concepts
stale_ids = [
    "f8e9e024-1502-4478-990a-bfe54c2493d9",  # Process Scheduling (deleted)
    "9cf1391c-0121-43fd-afc1-a1d5af493ba0",  # Authentication (deleted)
]
for sid in stale_ids:
    vs.qdrant.delete("aura_concepts", points_selector=[sid])
    print(f"Deleted centroid {sid}")

# Verify
pts, off = vs.qdrant.scroll("aura_concepts", limit=100)
print(f"\n{len(pts)} centroids remaining")
