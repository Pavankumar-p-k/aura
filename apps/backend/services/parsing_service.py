import logging
from typing import List, Dict
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter
import fitz  # PyMuPDF
from config import settings

logger = logging.getLogger(__name__)

class ParsingService:
    def __init__(self):
        self.converter = DocumentConverter()

    def extract_text_with_docling(self, file_path: str) -> List[Dict]:
        """
        Extracts structured text using Docling.
        Returns a list of dicts: [{"page": int, "text": str}]
        """
        try:
            result = self.converter.convert(file_path)
            doc = result.document
            pages = []
            for i, page in enumerate(doc.pages):
                text = ""
                if hasattr(page, 'export_to_text'):
                    text = page.export_to_text()
                elif hasattr(page, 'text'):
                    text = page.text
                elif hasattr(page, 'get_text'):
                    text = page.get_text()
                pages.append({
                    "page_number": i + 1,
                    "text": text
                })
            # If all pages have empty text, raise to trigger fallback
            if all(len(p['text'].strip()) == 0 for p in pages):
                raise Exception("Docling returned only empty pages")
            return pages
        except Exception as e:
            logger.error(f"Docling parsing failed: {e}")
            raise

    def extract_text_fallback(self, file_path: str) -> List[Dict]:
        """
        Fallback to PyMuPDF if Docling fails.
        """
        try:
            doc = fitz.open(file_path)
            pages = []
            for page in doc:
                pages.append({
                    "page_number": page.number + 1,
                    "text": page.get_text()
                })
            return pages
        except Exception as e:
            logger.error(f"PyMuPDF parsing failed: {e}")
            raise
