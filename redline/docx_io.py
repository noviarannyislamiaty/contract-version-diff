"""Write a contract text to .docx (used to build the .docx sample files)."""
from __future__ import annotations

from pathlib import Path


def text_to_docx(text: str, path: str | Path) -> Path:
    import docx  # type: ignore

    document = docx.Document()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            document.add_heading(line.lstrip("# "), level=1)
        else:
            document.add_paragraph(line)
    path = Path(path)
    document.save(str(path))
    return path
