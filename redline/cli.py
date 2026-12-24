"""Command line interface.

    python3 -m redline.cli compare data/msa_v1.md data/msa_v2.md --out outputs/msa
    python3 -m redline.cli demo --out outputs
    python3 -m redline.cli playbook
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .charts import change_overview_chart, redline_snapshot
from .pipeline import compare_files
from .playbook import PERSPECTIVES, PLAYBOOK
from .report import write_html, write_json

ROOT = Path(__file__).resolve().parents[1]
DEMO_PAIRS = [
    ("msa", "data/msa_v1.md", "data/msa_v2.md", "Master Services Agreement v1 vs v2"),
    ("nda", "data/nda_v1.txt", "data/nda_v2.txt", "Mutual NDA v1 vs v2"),
]


def run_compare(old: str | Path, new: str | Path, out_prefix: str | Path, title: str | None = None,
                perspective: str = "customer", threshold: float = 0.30, png: bool = True) -> dict:
    result = compare_files(old, new, title=title, perspective=perspective, threshold=threshold)
    out_prefix = Path(out_prefix)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    files = {}
    chart_name = None
    if png:
        chart = change_overview_chart(result, out_prefix.with_name(out_prefix.name + "_changes.png"))
        snap = redline_snapshot(result, out_prefix.with_name(out_prefix.name + "_redline.png"))
        files["chart_png"], files["redline_png"] = str(chart), str(snap)
        chart_name = chart.name
    files["html"] = str(write_html(result, out_prefix.with_name(out_prefix.name + "_redline.html"), chart_png=chart_name))
    files["json"] = str(write_json(result, out_prefix.with_name(out_prefix.name + "_changes.json")))
    return {"result": result, "files": files}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="redline", description="Contract redline diff & change summary (not legal advice)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare", help="compare two contract versions (.txt/.md/.docx)")
    c.add_argument("old")
    c.add_argument("new")
    c.add_argument("--out", default="outputs/comparison", help="output path prefix")
    c.add_argument("--title")
    c.add_argument("--perspective", choices=PERSPECTIVES, default="customer")
    c.add_argument("--threshold", type=float, default=0.30)
    c.add_argument("--no-png", action="store_true")
    d = sub.add_parser("demo", help="run the bundled MSA and NDA samples")
    d.add_argument("--out", default=str(ROOT / "outputs"))
    d.add_argument("--perspective", choices=PERSPECTIVES, default="customer")
    sub.add_parser("playbook", help="print the playbook rules as JSON")
    args = ap.parse_args(argv)

    if args.cmd == "playbook":
        print(json.dumps([r.to_dict() for r in PLAYBOOK], indent=2))
        return 0
    if args.cmd == "compare":
        for p in (args.old, args.new):
            if not Path(p).exists():
                print(f"error: file not found: {p}", file=sys.stderr)
                return 2
        out = run_compare(args.old, args.new, args.out, args.title, args.perspective, args.threshold, not args.no_png)
        print(out["result"].summary["text"])
        for k, v in out["files"].items():
            print(f"{k}: {v}")
        return 0
    # demo
    for name, old, new, title in DEMO_PAIRS:
        out = run_compare(ROOT / old, ROOT / new, Path(args.out) / name, title, args.perspective)
        print(out["result"].summary["headline"])
        for k, v in out["files"].items():
            print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
