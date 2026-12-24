"""PNG outputs: change overview chart and a rendered redline 'screenshot'."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .pipeline import ComparisonResult  # noqa: E402
from .summary import ranked  # noqa: E402

TEXT = "#191919"
MUTED = "#666666"
GRID = "#e3e3e3"
# ordinal single-hue ramp (light -> dark) for materiality levels
LEVEL_COLORS = {"low": "#84b9f3", "medium": "#338ced", "high": "#1b64be", "critical": "#0e3d7e"}
TYPES = ["modified", "added", "deleted", "moved"]


def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def change_overview_chart(result: ComparisonResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    changed = result.changed()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5.2), gridspec_kw={"width_ratios": [1, 1.4]})
    fig.patch.set_facecolor("white")

    # left: counts by change type, stacked by materiality level
    left = [0] * len(TYPES)
    for level, color in LEVEL_COLORS.items():
        vals = [sum(1 for c in changed if c.change_type == t and c.materiality_level == level) for t in TYPES]
        ax1.barh(TYPES, vals, left=left, color=color, edgecolor="white", linewidth=2, label=level, height=0.6)
        left = [a + b for a, b in zip(left, vals)]
    for i, total in enumerate(left):
        ax1.text(total + 0.1, i, str(total), va="center", color=TEXT, fontsize=10)
    ax1.invert_yaxis()
    ax1.set_xlabel("clauses", color=MUTED)
    ax1.set_title("Changes by type and materiality", color=TEXT, fontsize=12, loc="left")
    ax1.legend(title="materiality", frameon=False, fontsize=9, title_fontsize=9, loc="lower right")
    ax1.set_xlim(0, max(left + [1]) + 1.5)
    _style(ax1)

    # right: materiality score per changed clause (top 10)
    top = ranked(result.changes)[:10][::-1]
    labels = [c.label if len(c.label) <= 34 else c.label[:33] + "…" for c in top]
    ax2.barh(labels, [c.materiality_score for c in top],
             color=[LEVEL_COLORS.get(c.materiality_level, "#9c9c9c") for c in top], height=0.6)
    for i, c in enumerate(top):
        ax2.text(c.materiality_score + 1, i, f"{c.materiality_score:.0f}", va="center", color=TEXT, fontsize=9)
    ax2.set_xlim(0, 105)
    ax2.set_xlabel(f"materiality score (0-100, {result.perspective} perspective)", color=MUTED)
    ax2.set_title("Most material clause changes", color=TEXT, fontsize=12, loc="left")
    _style(ax2)

    fig.suptitle(result.title, color=TEXT, fontsize=13, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def redline_snapshot(result: ComparisonResult, path: str | Path, top_n: int = 4, width_chars: int = 128) -> Path:
    """Render the top-N changed clauses as a monospace redline image."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    items = ranked(result.changes)[:top_n]

    # layout: list of lines, each a list of (text, op)
    lines: list[list[tuple[str, str]]] = []
    for ch in items:
        lines.append([(f"{ch.label}  [{ch.change_type}, {ch.materiality_level} {ch.materiality_score:.0f}]", "head")])
        cur: list[tuple[str, str]] = []
        col = 0
        from .diff import tokenize
        for op in ch.ops:
            for tok in tokenize(op.text):
                if tok.isspace():
                    tok = " "
                if col + len(tok) > width_chars and tok != " ":
                    lines.append(cur)
                    cur, col = [], 0
                if col == 0 and tok == " ":
                    continue
                cur.append((tok, op.op))
                col += len(tok)
        if cur:
            lines.append(cur)
        lines.append([])

    fig_w, font_pt = 11.0, 9
    cw, lh = 0.6021 * font_pt / 72 / fig_w, 1.0  # DejaVu Sans Mono advance width
    height = max(3.0, 0.24 * len(lines) + 0.8)
    fig = plt.figure(figsize=(fig_w, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(len(lines) + 1.5, -1.2)
    ax.axis("off")
    ax.text(0.02, -0.4, f"Redline: {result.title}  (green = inserted, red strikethrough = deleted)",
            fontsize=10, color=MUTED, family="DejaVu Sans")
    colors = {"equal": (TEXT, None), "insert": ("#0b5a1c", "#e6f4ea"), "delete": ("#8a1c1c", "#fdecea")}
    for y, line in enumerate(lines, start=1):
        x = 0.02
        for tok, op in line:
            if op == "head":
                ax.text(x, y * lh, tok, fontsize=10, fontweight="bold", color=TEXT, family="DejaVu Sans Mono", va="center")
                continue
            fg, bg = colors[op]
            w = cw * len(tok)
            if bg:
                ax.add_patch(plt.Rectangle((x, y - 0.42), w, 0.84, color=bg, linewidth=0))
            ax.text(x, y, tok, fontsize=font_pt, color=fg, family="DejaVu Sans Mono", va="center")
            if op == "delete" and tok.strip():
                ax.plot([x, x + w], [y, y], color=fg, linewidth=0.9)
            if op == "insert" and tok.strip():
                ax.plot([x, x + w], [y + 0.38, y + 0.38], color=fg, linewidth=0.7)
            x += w
    fig.savefig(path, dpi=130, facecolor="white")
    plt.close(fig)
    return path
