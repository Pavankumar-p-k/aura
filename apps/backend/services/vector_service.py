import logging
from typing import List
from litellm import embedding
from qdrant_client import QdrantClient
from qdrant_client.http import models as rest
from config import settings

logger = logging.getLogger(__name__)

class VectorService:
    def __init__(self):
        self.qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
        self.collection_name = "aura_resources"
        self.concept_collection = "aura_concepts"
        self._ensure_collection()
        self._ensure_concept_collection()

    def _ensure_collection(self):
        try:
            self.qdrant.get_collection(self.collection_name)
        except Exception:
            logger.info(f"Creating Qdrant collection: {self.collection_name}")
            self.qdrant.create_collection(
                collection_name=self.collection_name,
                vectors_config=rest.VectorParams(
                    size=768, # Dimension for nomic-embed-text
                    distance=rest.Distance.COSINE
                )
            )

    async def get_embeddings(self, texts: List[str]) -> List[List[float]]:
        """
        Get embeddings using direct Ollama API with batching for performance.
        """
        import httpx
        try:
            async with httpx.AsyncClient() as client:
                # Ollama's /api/embed supports multiple inputs in the 'input' field
                res = await client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/embed",
                    json={
                        "model": settings.EMBEDDING_MODEL,
                        "input": texts
                    },
                    timeout=120.0
                )
                res.raise_for_status()
                data = res.json()
                if "embeddings" not in data:
                    logger.error(f"Ollama returned no embeddings: {data}")
                    raise Exception("No embeddings in response")
                return data["embeddings"]
        except Exception as e:
            logger.error(f"Embedding failed: {e}")
            # Fallback to sequential /api/embeddings if /api/embed fails
            logger.info("Attempting fallback to sequential /api/embeddings")
            try:
                async with httpx.AsyncClient() as client:
                    embeddings = []
                    for text in texts:
                        r = await client.post(
                            f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                            json={"model": settings.EMBEDDING_MODEL, "prompt": text},
                            timeout=60.0
                        )
                        r.raise_for_status()
                        embeddings.append(r.json()["embedding"])
                    return embeddings
            except Exception as fe:
                logger.error(f"Fallback embedding failed: {fe}")
                raise

    def _ensure_concept_collection(self):
        try:
            self.qdrant.get_collection(self.concept_collection)
        except Exception:
            logger.info(f"Creating Qdrant collection: {self.concept_collection}")
            self.qdrant.create_collection(
                collection_name=self.concept_collection,
                vectors_config=rest.VectorParams(
                    size=768,
                    distance=rest.Distance.COSINE
                )
            )

    def upsert_chunks(self, points: List[rest.PointStruct]):
        self.qdrant.upsert(
            collection_name=self.collection_name,
            points=points
        )

    def upsert_concept_centroid(self, concept_id: str, subject_id: str, name: str, vector: list):
        point = rest.PointStruct(
            id=concept_id,
            vector=vector,
            payload={
                "concept_id": concept_id,
                "subject_id": subject_id,
                "name": name,
            }
        )
        self.qdrant.upsert(
            collection_name=self.concept_collection,
            points=[point]
        )

    def delete_concept_centroid(self, concept_id: str):
        self.qdrant.delete(
            collection_name=self.concept_collection,
            points_selector=rest.FilterSelector(
                filter=rest.Filter(
                    must=[rest.FieldCondition(
                        key="concept_id",
                        match=rest.MatchValue(value=concept_id)
                    )]
                )
            )
        )

    def search_concepts(self, vector: list, subject_id: str, limit: int = 5) -> list:
        response = self.qdrant.query_points(
            collection_name=self.concept_collection,
            query=vector,
            query_filter=rest.Filter(
                must=[rest.FieldCondition(
                    key="subject_id",
                    match=rest.MatchValue(value=subject_id)
                )]
            ),
            limit=limit,
            with_payload=True
        )
        return response.points

    def retrieve_chunk_vectors(self, embedding_ids: list) -> list:
        points = self.qdrant.retrieve(
            collection_name=self.collection_name,
            ids=embedding_ids,
            with_vectors=True,
            with_payload=False
        )
        return [p.vector for p in points if p.vector]

    def search_chunks(self, vector: List[float], subject_id: str, limit: int = 5) -> List[rest.ScoredPoint]:
        """
        Search for relevant chunks in Qdrant.
        """
        # Using query_points as search is deprecated/missing in latest client
        response = self.qdrant.query_points(
            collection_name=self.collection_name,
            query=vector,
            query_filter=rest.Filter(
                must=[
                    rest.FieldCondition(
                        key="subject_id",
                        match=rest.MatchValue(value=subject_id)
                    )
                ]
            ),
            limit=limit,
            with_payload=True
        )
        return response.points

    def delete_by_resource_id(self, resource_id: str):
        self.qdrant.delete(
            collection_name=self.collection_name,
            points_selector=rest.FilterSelector(
                filter=rest.Filter(
                    must=[
                        rest.FieldCondition(
                            key="resource_id",
                            match=rest.MatchValue(value=resource_id)
                        )
                    ]
                )
            )
        )
