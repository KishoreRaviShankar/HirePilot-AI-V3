from pathlib import Path
import pymupdf as fitz
from docx import Document

def extract_resume(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        with fitz.open(stream=data, filetype="pdf") as pdf:
            text = "\n".join(page.get_text("text") for page in pdf)
    elif suffix == ".docx":
        import io
        doc = Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs)
        for table in doc.tables:
            for row in table.rows:
                text += "\n" + " | ".join(cell.text for cell in row.cells)
    elif suffix == ".txt":
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValueError("Supported resume formats: PDF, DOCX and TXT.")
    if not text.strip():
        raise ValueError("No readable text found. If this is a scanned PDF, OCR is required.")
    return text


def local_profile(text):
    """Conservative contact extraction; no inferred qualifications."""
    import re
    from app.schemas import CandidateProfile
    email = re.search(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', text)
    return CandidateProfile(email=email.group(0) if email else '', missing_information=['Local extraction only: review resume text and complete profile manually. AI analysis unavailable.'])
