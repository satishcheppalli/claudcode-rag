"""Document processing — text extraction and chunking."""

from __future__ import annotations

import io
import re
import structlog

from backend.exceptions import ExtractionException

logger = structlog.get_logger(__name__)

# Supported text extraction types
TEXT_TYPES = {".pdf", ".docx", ".doc", ".pptx", ".ppt"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".svg"}


class DocumentService:

    def extract_text(self, file_bytes: bytes, filename: str, ext: str) -> str:
        """Extract text from a document. Raises ExtractionException on failure."""
        ext = ext.lower()
        try:
            if ext == ".pdf":
                return self._extract_pdf(file_bytes, filename)
            elif ext in (".docx", ".doc"):
                return self._extract_docx(file_bytes, filename)
            elif ext in (".pptx", ".ppt"):
                return self._extract_pptx(file_bytes, filename)
            else:
                return ""
        except ExtractionException:
            raise
        except Exception as e:
            logger.error("extraction_failed", filename=filename, ext=ext,
                         error=str(e), exc_info=True)
            raise ExtractionException(filename, str(e))

    def _extract_pdf(self, file_bytes: bytes, filename: str) -> str:
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            if reader.is_encrypted:
                raise ExtractionException(filename, "password-protected PDF")
            pages = []
            for i, page in enumerate(reader.pages):
                text = page.extract_text()
                if text:
                    pages.append(text.strip())
            result = "\n\n".join(pages)
            if not result.strip():
                logger.warning("pdf_no_text", filename=filename)
            return result
        except ExtractionException:
            raise
        except Exception as e:
            logger.error("pdf_extraction_error", filename=filename, error=str(e))
            raise ExtractionException(filename, str(e))

    def _extract_docx(self, file_bytes: bytes, filename: str) -> str:
        try:
            from docx import Document
            doc = Document(io.BytesIO(file_bytes))
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            # Also extract text from tables
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        text = cell.text.strip()
                        if text:
                            paragraphs.append(text)
            return "\n\n".join(paragraphs)
        except Exception as e:
            logger.error("docx_extraction_error", filename=filename, error=str(e))
            raise ExtractionException(filename, str(e))

    def _extract_pptx(self, file_bytes: bytes, filename: str) -> str:
        try:
            from pptx import Presentation
            prs = Presentation(io.BytesIO(file_bytes))
            slides = []
            for i, slide in enumerate(prs.slides):
                texts = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for paragraph in shape.text_frame.paragraphs:
                            text = paragraph.text.strip()
                            if text:
                                texts.append(text)
                    if shape.has_table:
                        for row in shape.table.rows:
                            for cell in row.cells:
                                text = cell.text.strip()
                                if text:
                                    texts.append(text)
                if texts:
                    slides.append(f"Slide {i + 1}:\n" + "\n".join(texts))
            return "\n\n".join(slides)
        except Exception as e:
            logger.error("pptx_extraction_error", filename=filename, error=str(e))
            raise ExtractionException(filename, str(e))

    def chunk_text(self, text: str, chunk_size: int = 512,
                   chunk_overlap: int = 50) -> list[str]:
        """Split text into overlapping chunks by token approximation."""
        if not text or not text.strip():
            return []

        # Split into sentences first for cleaner chunks
        sentences = re.split(r'(?<=[.!?])\s+', text)
        chunks = []
        current_chunk = []
        current_length = 0

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            # Approximate tokens as words / 0.75
            words = sentence.split()
            sentence_tokens = len(words)

            if current_length + sentence_tokens > chunk_size and current_chunk:
                chunk_text = " ".join(current_chunk)
                chunks.append(chunk_text)

                # Overlap: keep last few sentences
                overlap_tokens = 0
                overlap_start = len(current_chunk)
                for j in range(len(current_chunk) - 1, -1, -1):
                    overlap_tokens += len(current_chunk[j].split())
                    if overlap_tokens >= chunk_overlap:
                        overlap_start = j
                        break
                current_chunk = current_chunk[overlap_start:]
                current_length = sum(len(s.split()) for s in current_chunk)

            current_chunk.append(sentence)
            current_length += sentence_tokens

        if current_chunk:
            chunks.append(" ".join(current_chunk))

        return chunks

    def is_image_file(self, ext: str) -> bool:
        return ext.lower() in IMAGE_TYPES

    def is_text_file(self, ext: str) -> bool:
        return ext.lower() in TEXT_TYPES
