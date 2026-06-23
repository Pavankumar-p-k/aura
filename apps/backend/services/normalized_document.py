"""NormalizedDocument — the canonical knowledge format.

Every source type (PDF, website, video, paper, notebook, code) normalizes
to this format before entering the AURA pipeline.

  ANY SOURCE → Extractor → NormalizedDocument → Chunker → Embedder → Graph
"""
from dataclasses import dataclass, field
from typing import Optional, List
from datetime import datetime


@dataclass
class DocumentSection:
    title: str
    content: str
    level: int = 1  # heading depth
    page_number: Optional[int] = None


@dataclass
class DocumentCitation:
    text: str
    source: str
    url: Optional[str] = None


@dataclass
class NormalizedDocument:
    """Universal output format for all source extractors."""
    source_id: str
    title: str
    source_type: str

    extracted_text: str
    sections: List[DocumentSection] = field(default_factory=list)
    chunks: List[str] = field(default_factory=list)
    citations: List[DocumentCitation] = field(default_factory=list)

    metadata: dict = field(default_factory=dict)

    language: str = "en"
    word_count: int = 0
    character_count: int = 0

    def compute_stats(self):
        self.word_count = len(self.extracted_text.split())
        self.character_count = len(self.extracted_text)
        return self

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "source_type": self.source_type,
            "extracted_text_preview": self.extracted_text[:500] if self.extracted_text else "",
            "extracted_text_length": len(self.extracted_text),
            "sections": [
                {"title": s.title, "content_preview": s.content[:200],
                 "level": s.level, "page_number": s.page_number}
                for s in self.sections
            ],
            "chunk_count": len(self.chunks),
            "citation_count": len(self.citations),
            "word_count": self.word_count,
            "character_count": self.character_count,
            "metadata": self.metadata,
            "language": self.language,
        }
