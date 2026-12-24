"""HTML redline report and JSON change log writers."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from .classify import ClauseChange
from .numeric import extract_numbers
from .pipeline import ComparisonResult

CSS = """
:root{--surface:#ffffff;--text:#191919;--muted:#666666;--ins:#e6f4ea;--ins-text:#0b5a1c;
--del:#fdecea;--del-text:#8a1c1c;--num:#fff3c4;--border:#e3e3e3;
--lvl-low:#84b9f3;--lvl-medium:#338ced;--lvl-high:#1b64be;--lvl-critical:#0e3d7e}
body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:var(--text);
background:var(--surface);max-width:1100px;margin:2rem auto;padding:0 1rem;line-height:1.5}
h1{font-size:1.6rem;margin-bottom:.2rem} .muted{color:var(--muted)}
.cards{display:flex;gap:.8rem;flex-wrap:wrap;margin:1rem 0}
.card{border:1px solid var(--border);border-radius:8px;padding:.6rem 1rem;min-width:110px}
.card b{display:block;font-size:1.4rem}
table{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.92rem}
th,td{border-bottom:1px solid var(--border);padding:.4rem .5rem;text-align:left;vertical-align:top}
.badge{display:inline-block;padding:0 .5rem;border-radius:10px;font-size:.8rem;color:#fff}
.lvl-none{background:#9c9c9c}.lvl-low{background:var(--lvl-low);color:#191919}
.lvl-medium{background:var(--lvl-medium)}.lvl-high{background:var(--lvl-high)}
.lvl-critical{background:var(--lvl-critical)}
.type{font-variant:small-caps;font-weight:600}
.clause{border:1px solid var(--border);border-radius:8px;padding:.8rem 1rem;margin:1rem 0}
.clause h3{margin:.1rem 0 .4rem;font-size:1.05rem}
ins{background:var(--ins);color:var(--ins-text);text-decoration:underline}
del{background:var(--del);color:var(--del-text)}
mark.num{background:var(--num);font-weight:700}
.flags li{margin:.15rem 0} pre.summary{white-space:pre-wrap;background:#f7f7f7;padding:1rem;border-radius:8px}
footer{margin:2rem 0;color:var(--muted);font-size:.85rem}
"""


BARE_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?%?")


def _highlight_numbers(text: str) -> str:
    """Wrap numeric facts (and bare numbers, e.g. a diffed amount without its
    currency code) in <mark class="num">."""
    spans = [(f.start, f.end) for f in extract_numbers(text)]
    for m in BARE_NUMBER_RE.finditer(text):
        if not any(m.start() < e and s < m.end() for s, e in spans):
            spans.append((m.start(), m.end()))
    out, pos = [], 0
    for start, end in sorted(spans):
        out.append(html.escape(text[pos:start]))
        out.append(f'<mark class="num">{html.escape(text[start:end])}</mark>')
        pos = end
    out.append(html.escape(text[pos:]))
    return "".join(out)


def render_redline_html(ch: ClauseChange) -> str:
    parts = []
    for op in ch.ops:
        if op.op == "equal":
            parts.append(html.escape(op.text))
        elif op.op == "insert":
            parts.append(f"<ins>{_highlight_numbers(op.text)}</ins>")
        else:
            parts.append(f"<del>{_highlight_numbers(op.text)}</del>")
    return "".join(parts)


def render_html(result: ComparisonResult, chart_png: str | None = None, show_unchanged: bool = False) -> str:
    s = result.summary
    bt, bl = s["counts_by_type"], s["counts_by_level"]
    cards = "".join(
        f'<div class="card"><span class="muted">{html.escape(k)}</span><b>{v}</b></div>'
        for k, v in [("clauses (old)", len(result.old_clauses)), ("clauses (new)", len(result.new_clauses)),
                     ("modified", bt["modified"]), ("added", bt["added"]), ("deleted", bt["deleted"]),
                     ("moved only", bt["moved"]), ("critical", bl["critical"]), ("high", bl["high"])]
    )
    rows = []
    from .summary import ranked
    for ch in ranked(result.changes):
        flags = "<br>".join(html.escape(h.evidence) for h in ch.rule_hits) or "<span class='muted'>-</span>"
        rows.append(
            f"<tr><td><a href='#{ch.change_id}'>{html.escape(ch.label)}</a></td>"
            f"<td class='type'>{ch.change_type}{' + moved' if ch.moved and ch.change_type == 'modified' else ''}</td>"
            f"<td><span class='badge lvl-{ch.materiality_level}'>{ch.materiality_level}</span> "
            f"{ch.materiality_score:.0f}</td><td>{flags}</td></tr>"
        )
    blocks = []
    for ch in result.changes:
        if ch.change_type == "unchanged" and not show_unchanged:
            continue
        nums = "".join(f"<li>{html.escape(n.describe())}</li>" for n in ch.numeric_changes)
        flags = "".join(f"<li><b>{html.escape(h.title)}</b> ({html.escape(h.party_at_risk)} risk, "
                        f"+{h.applied_weight:g}): {html.escape(h.evidence)}</li>" for h in ch.rule_hits)
        blocks.append(
            f"<div class='clause' id='{ch.change_id}'><h3>{html.escape(ch.label)} "
            f"<span class='badge lvl-{ch.materiality_level}'>{ch.materiality_level} {ch.materiality_score:.0f}</span> "
            f"<span class='type muted'>{ch.change_type}</span></h3>"
            f"<div class='muted'>topic: {ch.topic} · alignment similarity: {ch.similarity:.2f}"
            f"{' · renumbered' if ch.renumbered else ''}{' · moved' if ch.moved else ''}</div>"
            f"<p>{render_redline_html(ch)}</p>"
            + (f"<div><b>Numeric changes</b><ul>{nums}</ul></div>" if nums else "")
            + (f"<div><b>Playbook flags</b><ul class='flags'>{flags}</ul></div>" if flags else "")
            + "</div>"
        )
    chart = f'<img src="{html.escape(chart_png)}" alt="Changes by type and materiality" style="max-width:100%">' if chart_png else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(result.title)} - Redline</title>
<style>{CSS}</style></head><body>
<h1>{html.escape(result.title)}</h1>
<div class="muted">Perspective: {html.escape(result.perspective)} · generated {html.escape(result.meta.get('generated_utc', ''))}
 · fictional sample client: Harrowgate &amp; Pell Legal Ops</div>
<div class="cards">{cards}</div>
<h2>Summary</h2><pre class="summary">{html.escape(s['text'])}</pre>
{chart}
<h2>Changes ranked by materiality</h2>
<table><thead><tr><th>Clause</th><th>Type</th><th>Materiality</th><th>Flags</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h2>Clause-by-clause redline</h2>
<p class="muted"><ins>inserted</ins> · <del>deleted</del> · <mark class="num">numbers</mark> inside changes</p>
{''.join(blocks)}
<footer>Generated by contract-version-diff. Automated review aid only - not legal advice.</footer>
</body></html>"""


def write_html(result: ComparisonResult, path: str | Path, chart_png: str | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(result, chart_png=chart_png), encoding="utf-8")
    return path


def write_json(result: ComparisonResult, path: str | Path, include_unchanged: bool = True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(include_unchanged), indent=2, ensure_ascii=False), encoding="utf-8")
    return path
