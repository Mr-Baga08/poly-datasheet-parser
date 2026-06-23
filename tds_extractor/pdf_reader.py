"""Read a PDF into plain text lines. pdfplumber handles both the
table-style and free-text datasheets in our sample set."""
import pdfplumber


def read_pdf_text(path):
    """Return (full_text, lines). lines are stripped, blank lines dropped."""
    parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            t = page.extract_text() or ""
            parts.append(t)
    full = "\n".join(parts)
    lines = [ln.strip() for ln in full.splitlines() if ln.strip()]
    return full, lines
