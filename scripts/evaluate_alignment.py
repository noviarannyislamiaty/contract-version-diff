"""Measure alignment accuracy on the bundled samples and on 50 synthetic variants."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from redline.evaluate import run  # noqa: E402
from redline.parser import parse_file  # noqa: E402
from redline.pipeline import compare_files  # noqa: E402

expected = json.loads((ROOT / "data" / "expected_alignment.json").read_text())
report = {}
for name, old, new in [("msa", "msa_v1.md", "msa_v2.md"), ("nda", "nda_v1.txt", "nda_v2.txt")]:
    t0 = time.perf_counter()
    res = compare_files(ROOT / "data" / old, ROOT / "data" / new)
    elapsed = time.perf_counter() - t0
    got = {c.old.number: (c.new.number if c.new else None) for c in res.changes if c.old}
    exp = expected[name]["pairs"]
    correct = sum(1 for k, v in exp.items() if got.get(k, "missing") == v)
    report[name] = {"clauses_old": len(res.old_clauses), "clauses_new": len(res.new_clauses),
                    "alignment_correct": correct, "alignment_total": len(exp),
                    "end_to_end_ms": round(elapsed * 1000, 1)}
report["synthetic_msa_variants"] = run(parse_file(ROOT / "data" / "msa_v1.md"), seeds=50)
out = ROOT / "outputs" / "alignment_eval.json"
out.write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
