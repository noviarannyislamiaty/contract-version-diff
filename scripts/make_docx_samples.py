"""Build data/msa_v1.docx and data/msa_v2.docx from the markdown samples."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from redline.docx_io import text_to_docx  # noqa: E402

for v in ("v1", "v2"):
    src = ROOT / "data" / f"msa_{v}.md"
    out = text_to_docx(src.read_text(encoding="utf-8"), ROOT / "data" / f"msa_{v}.docx")
    print("wrote", out.relative_to(ROOT))
