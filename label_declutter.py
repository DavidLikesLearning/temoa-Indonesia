"""Force-directed label placement for matplotlib maps/scatter plots.

Generalized from a working implementation (temoa/make_conus_maps.py) that
resolves label overlap even in dense clusters (e.g. small, closely-packed
US grid zones in the mid-Atlantic/Northeast). Anchors that end up displaced
get a thin leader line + dot back to their true position, so the reader can
still tell which label belongs to which point/region.

Usage:
    from label_declutter import declutter_labels

    anchors = {"A": (lon1, lat1), "B": (lon2, lat2), ...}   # data coords
    labels  = {"A": "A\n12.3", "B": "B\n4.1", ...}          # text per anchor
    declutter_labels(ax, fig, anchors, labels)

Import this module directly (same directory) or copy the function body into
the generated chart script — it has no dependencies beyond matplotlib/numpy
and is not tied to any particular geography, dataset, or region list.
"""

import itertools
import math

import numpy as np


def declutter_labels(
    ax,
    fig,
    anchors,
    texts_content,
    fontsize=5.5,
    max_iter=80,
    pad_px=3.0,
    leader_thresh=0.35,
    leader_color="#555555",
    label_bg="white",
    label_alpha=0.85,
):
    """Place a text label at each anchor, then iteratively nudge overlapping
    labels apart in pixel space until none overlap (or max_iter is hit).

    Args:
        ax, fig: matplotlib Axes/Figure the labels are drawn on.
        anchors: {key: (x, y)} in data coordinates — the true point each
            label refers to (e.g. a region centroid).
        texts_content: {key: str} the label text for each anchor. Keys not
            present here are skipped (lets you label a subset of anchors).
        fontsize: label font size in points.
        max_iter: max nudge passes. 80 is enough for ~25-30 dense anchors;
            raise it if a cluster still overlaps after the pass (see the
            multi-panel note in SKILL.md — small panels need more headroom,
            not just more iterations).
        pad_px: minimum gap enforced between label bounding boxes, in
            display pixels.
        leader_thresh: if a label's final position is farther than this
            (in DATA units) from its true anchor, draw a leader line + dot
            back to the anchor so identity stays unambiguous.
        leader_color, label_bg, label_alpha: styling for the leader line
            and the label's background box.

    Returns:
        {key: matplotlib.text.Text} the placed label objects, keyed the
        same as texts_content.
    """
    texts = {}
    for key, (x, y) in anchors.items():
        if key not in texts_content:
            continue
        texts[key] = ax.text(
            x, y, texts_content[key], ha="center", va="center",
            fontsize=fontsize, fontweight="bold", zorder=6,
            bbox=dict(boxstyle="round,pad=0.15", fc=label_bg,
                      alpha=label_alpha, ec="none"),
        )

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()

    for _ in range(max_iter):
        moved = False
        bboxes = {k: t.get_window_extent(renderer=renderer) for k, t in texts.items()}
        for k1, k2 in itertools.combinations(texts, 2):
            b1, b2 = bboxes[k1], bboxes[k2]
            ox = min(b1.x1, b2.x1) - max(b1.x0, b2.x0)
            oy = min(b1.y1, b2.y1) - max(b1.y0, b2.y0)
            if ox > -pad_px and oy > -pad_px:
                moved = True
                c1 = np.array([(b1.x0 + b1.x1) / 2, (b1.y0 + b1.y1) / 2])
                c2 = np.array([(b2.x0 + b2.x1) / 2, (b2.y0 + b2.y1) / 2])
                delta = c2 - c1
                dist = float(np.hypot(*delta))
                unit = delta / dist if dist > 1e-6 else np.array([1.0, 0.3])
                push = (max(ox, oy) + pad_px) * 0.55
                p1 = ax.transData.inverted().transform(
                    ax.transData.transform(texts[k1].get_position()) - unit * push)
                p2 = ax.transData.inverted().transform(
                    ax.transData.transform(texts[k2].get_position()) + unit * push)
                texts[k1].set_position(tuple(p1))
                texts[k2].set_position(tuple(p2))
        if not moved:
            break
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()

    for key, (x, y) in anchors.items():
        if key not in texts:
            continue
        nx, ny = texts[key].get_position()
        if math.hypot(nx - x, ny - y) > leader_thresh:
            ax.plot([x, nx], [y, ny], color=leader_color, linewidth=0.5, zorder=5)
            ax.plot([x], [y], marker="o", color=leader_color, markersize=1.8, zorder=5)

    return texts
