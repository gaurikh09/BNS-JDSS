"""Result charts for the BNS-JDSS report (and the paper).

Every value is read from a measured file in data/validation/ at run time.
Nothing is typed in by hand.  Output: docs/report_assets/charts/*.png (300 dpi).

    .venv\\Scripts\\python.exe docs\\report_build\\make_result_charts.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams

ROOT = Path(__file__).resolve().parents[2]
VAL = ROOT / "data" / "validation"
OUT = ROOT / "docs" / "report_assets" / "charts"
OUT.mkdir(parents=True, exist_ok=True)

NAVY, TEAL, AMBER, GREY, LIGHT, RED = "#0F2942", "#2A8C9A", "#D9892B", "#8A94A0", "#9DB6D0", "#B5473A"
rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
    "font.size": 11, "axes.titlesize": 12, "axes.labelsize": 11,
    "xtick.labelsize": 10.5, "ytick.labelsize": 10.5, "legend.fontsize": 10,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#444444", "axes.linewidth": 0.8,
    "savefig.dpi": 300, "figure.dpi": 100,
})


def load(name):
    return json.loads((VAL / name).read_text(encoding="utf-8"))


def finish(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=300, facecolor="white")
    plt.close(fig)
    print("wrote", OUT / name)


def clean_axes(ax, grid_axis="y"):
    ax.grid(axis=grid_axis, color="#D8DCE1", linewidth=0.6)
    ax.set_axisbelow(True)


def label_bars(ax, bars, fmt="{:.3f}", size=8.5, dy=0.012):
    for b in bars:
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + dy, fmt.format(b.get_height()),
                ha="center", va="bottom", fontsize=size, color="#222222")


def grouped(ax, groups, series, colours, labels, width=0.8, fmt="{:.3f}", size=8.5, dy=0.012):
    n = len(series)
    w = width / n
    for i, (vals, col, lab) in enumerate(zip(series, colours, labels)):
        xs = [g + (i - (n - 1) / 2) * w for g in range(len(groups))]
        bars = ax.bar(xs, vals, w * 0.92, color=col, label=lab)
        label_bars(ax, bars, fmt, size, dy)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels(groups)


# ── 1. retrieval method comparison (held-out set) ───────────────────
def chart_retrieval_methods():
    # Source: data/validation/hybrid_weight_tuning.json -> held_out["1.0"] (BM25 only),
    #         held_out["0.0"] (dense only), held_out["0.1"] (hybrid, alpha = 0.1)
    tune = load("hybrid_weight_tuning.json")["held_out"]
    # Source: data/validation/reranker_eval_bge-reranker-v2-m3.json ->
    #         results["10"]["0.25"]["held-out"] (hybrid + re-ranker, top 10, beta = 0.25)
    rr = load("reranker_eval_bge-reranker-v2-m3.json")["results"]["10"]["0.25"]["held-out"]
    rows = [tune["1.0"], tune["0.0"], tune["0.1"], rr]
    groups = ["BM25 only", "Dense only", "Hybrid\n(\u03b1 = 0.1)", "Hybrid +\nre-ranker"]
    fig, ax = plt.subplots(figsize=(6.6, 3.7))
    grouped(ax, groups, [[r[k] for r in rows] for k in ("MRR", "R@1", "R@5")],
            [NAVY, TEAL, LIGHT], ["MRR", "Recall@1", "Recall@5"], width=0.82)
    ax.set_ylim(0, 1.25)
    ax.set_ylabel("Score (held-out set, 34 queries)")
    clean_axes(ax)
    ax.legend(ncol=3, frameon=False, loc="upper left")
    finish(fig, "fig_retrieval_methods.png")


# ── 2. alpha tuning curve ───────────────────────────────────────────
def chart_alpha_tuning():
    # Source: data/validation/hybrid_weight_tuning.json -> dev[alpha]["MRR"] and held_out[alpha]["MRR"]
    t = load("hybrid_weight_tuning.json")
    alphas = sorted(t["dev"], key=float)
    xs = [float(a) for a in alphas]
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    ax.plot(xs, [t["dev"][a]["MRR"] for a in alphas], "-o", color=NAVY, lw=2, ms=5,
            label="Development set (26 queries)")
    ax.plot(xs, [t["held_out"][a]["MRR"] for a in alphas], "-s", color=AMBER, lw=2, ms=5,
            label="Held-out set (34 queries)")
    ax.set_xlabel("\u03b1  (0 = dense only, 1 = BM25 only)")
    ax.set_ylabel("MRR")
    ax.set_ylim(0.5, 0.9)
    ax.set_xticks(xs)
    clean_axes(ax)
    ax.legend(frameon=False, loc="upper right")
    finish(fig, "fig_alpha_tuning.png")


# ── 3. multilingual: glossary effect and Hindi-index before/after ───
def chart_multilingual():
    # Source: data/validation/multilingual_eval.json -> "<set>/plain" and "<set>/pipeline" MRR
    m = load("multilingual_eval.json")
    # Source: data/validation/hindi_eval_before_multilingual.json and
    #         data/validation/hindi_eval_after_multilingual.json -> "<set>/pipeline" MRR
    before = load("hindi_eval_before_multilingual.json")
    after = load("hindi_eval_after_multilingual.json")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.6, 3.9), gridspec_kw={"width_ratios": [1, 1.25]})
    g1 = ["Hinglish", "Devanagari", "English\n(dev)"]
    sets = ["hinglish", "devanagari", "english-dev"]
    grouped(a1, g1, [[m[s + "/plain"]["MRR"] for s in sets], [m[s + "/pipeline"]["MRR"] for s in sets]],
            [GREY, NAVY], ["Original query", "With glossary expansion"], width=0.8, size=9)
    a1.set_ylim(0, 1.18); a1.set_ylabel("MRR")
    a1.set_title("(a) Glossary expansion", loc="left")
    clean_axes(a1); a1.legend(frameon=False, loc="upper left", fontsize=9)
    g2 = ["Hinglish\n(24)", "Devanagari\n(12)", "Devanagari-hi\n(25)", "English dev\n(26)"]
    sets2 = ["hinglish", "devanagari", "devanagari-hi", "english-dev"]
    grouped(a2, g2, [[before[s + "/pipeline"]["MRR"] for s in sets2],
                     [after[s + "/pipeline"]["MRR"] for s in sets2]],
            [GREY, TEAL], ["Before Hindi index", "After Hindi index"], width=0.8, size=9)
    a2.set_ylim(0, 1.18)
    a2.set_title("(b) Effect of indexing the Hindi text", loc="left")
    clean_axes(a2); a2.legend(frameon=False, loc="upper left", fontsize=9)
    finish(fig, "fig_multilingual.png")


# ── 4. search latency ───────────────────────────────────────────────
def chart_latency():
    # Source: data/validation/search_latency_before.json -> <type>.function_mean_s / function_p95_s
    # Source: data/validation/search_latency_after.json  -> <type>.function_mean_s / function_p95_s
    b, a = load("search_latency_before.json"), load("search_latency_after.json")
    types = ["english", "devanagari", "hinglish"]
    names = ["English", "Devanagari", "Hinglish"]
    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.5), sharey=True)
    for ax, key, ttl in zip(axes, ("function_mean_s", "function_p95_s"),
                            ("(a) Mean", "(b) 95th percentile")):
        grouped(ax, names, [[b[t][key] for t in types], [a[t][key] for t in types]],
                [GREY, NAVY], ["Before Hindi index", "After Hindi index"], width=0.78,
                fmt="{:.3f}", size=8.5, dy=0.006)
        ax.set_title(ttl, loc="left")
        clean_axes(ax)
    axes[0].set_ylabel("Search time (s, 30 queries per type)")
    axes[0].set_ylim(0, 0.42)
    axes[0].legend(frameon=False, loc="upper left", fontsize=9)
    finish(fig, "fig_latency.png")


# ── 5. Hindi import status per Act ──────────────────────────────────
def chart_hindi_import():
    # Source: data/validation/hindi_import_report.json -> acts[].act, acts[].counts
    #         (verified, needs_review, missing, unmatched)
    rep = load("hindi_import_report.json")["acts"]
    acts = [a["act"] for a in rep]
    keys = [("verified", NAVY, "Verified"), ("needs_review", AMBER, "Needs review"),
            ("missing", RED, "Missing"), ("unmatched", GREY, "Unmatched")]
    fig, ax = plt.subplots(figsize=(6.6, 3.0))
    ypos = list(range(len(acts)))[::-1]
    left = [0] * len(acts)
    total = [sum(a["counts"].values()) for a in rep]
    for k, col, lab in keys:
        vals = [a["counts"][k] for a in rep]
        ax.barh(ypos, vals, left=left, color=col, label=lab, height=0.55)
        for y, v, l in zip(ypos, vals, left):
            if v >= 0.07 * max(total):
                ax.text(l + v / 2, y, str(v), ha="center", va="center", color="white", fontsize=10)
        left = [l + v for l, v in zip(left, vals)]
    for y, a, t in zip(ypos, rep, total):
        c = a["counts"]
        ax.text(t + 6, y, f"{t} sections\n(missing {c['missing']}, unmatched {c['unmatched']})",
                va="center", fontsize=8.5, color="#222222")
    ax.set_yticks(ypos); ax.set_yticklabels(acts)
    ax.set_xlim(0, max(total) * 1.38)
    ax.set_xlabel("Number of sections")
    clean_axes(ax, "x")
    ax.legend(ncol=4, frameon=False, loc="upper center", bbox_to_anchor=(0.45, 1.2), fontsize=9.5)
    finish(fig, "fig_hindi_import.png")


# ── 6. re-ranker comparison ─────────────────────────────────────────
def chart_rerankers():
    # Source: data/validation/reranker_eval_bge-reranker-v2-m3.json -> first_stage (no re-ranker)
    #         and results["10"]["0.25"] (bge-reranker-v2-m3)
    # Source: data/validation/reranker_eval_mmarco-mMiniLMv2-L12-H384-v1.json -> results["10"]["0.25"]
    # Source: data/validation/reranker_eval_bge-reranker-base.json -> results["10"]["0.25"]
    v2 = load("reranker_eval_bge-reranker-v2-m3.json")
    mm = load("reranker_eval_mmarco-mMiniLMv2-L12-H384-v1.json")
    bb = load("reranker_eval_bge-reranker-base.json")
    rows = [("No re-ranker\n(first stage)", v2["first_stage"]),
            ("mMiniLM-L12\n(mmarco)", mm["results"]["10"]["0.25"]),
            ("bge-reranker\n-base", bb["results"]["10"]["0.25"]),
            ("bge-reranker\n-v2-m3", v2["results"]["10"]["0.25"])]
    fig, ax = plt.subplots(figsize=(6.6, 3.7))
    grouped(ax, [r[0] for r in rows],
            [[r[1][s]["MRR"] for r in rows] for s in ("dev", "held-out", "long")],
            [LIGHT, NAVY, AMBER], ["Development (26)", "Held-out (34)", "Long-section (16)"],
            width=0.82, size=8.5)
    ax.set_ylim(0, 1.14); ax.set_ylabel("MRR")
    clean_axes(ax)
    ax.legend(ncol=3, frameon=False, loc="upper left", fontsize=9.5)
    finish(fig, "fig_rerankers.png")


if __name__ == "__main__":
    chart_retrieval_methods()
    chart_alpha_tuning()
    chart_multilingual()
    chart_latency()
    chart_hindi_import()
    chart_rerankers()

