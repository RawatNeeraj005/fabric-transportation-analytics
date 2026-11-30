"""Render dashboard DESIGN MOCKUPS (PNG) for fabric-transportation-analytics.

These are design mockups, not Power BI screenshots. Every number is computed here from the synthetic
NYC-taxi-style sample (data/sample/*.csv) by running the repo's own lakehouse SQL
(src/sql/lakehouse/*.sql) and the DuckDB KPI views (tests/sql/kpi_views_duckdb.sql) in DuckDB, using the
same harness helpers as tests/validate.py (first batch only, no incremental test batch).

    python screenshots/mockups/generate_mockups.py

Needs duckdb, pyyaml (imported by tests/validate.py), matplotlib, pandas, numpy. Deterministic.
Layout follows PowerBI.md. Profit uses the ILLUSTRATIVE cost assumptions in cfg_cost_assumption and is
labelled "estimated" wherever it appears.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import duckdb
import pandas as pd

# ============================================================================
# Mockup kit (shared across portfolio repos; copied verbatim into each
# generate_mockups.py so every repo stays self-contained).
# Neutral dashboard canvas: title bar, filter pills, KPI cards, chart panels,
# footer watermark. Deliberately NOT styled like any BI product's UI.
# Layout units are logical pixels on a 1600 x 900 canvas, saved at 2x.
# ============================================================================
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import FancyBboxPatch, PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

W, H = 1600, 900
SCALE = 2  # saved at 2x -> 3200 x 1800 px
NL = chr(10)  # newline for multi-line tick labels

# Palette (validated reference categorical order; light mode)
PAGE, SURFACE = "#f5f6f8", "#ffffff"
INK, INK2, INK3 = "#191919", "#5f6368", "#8a9097"
GRID, BASE, BORDER = "#e7e7e7", "#c2c2c2", "#e1e4e8"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
MAGENTA, GREEN, VIOLET, RED = "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"
SERIES = [BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED]
NEUTRAL = "#aab0b8"          # de-emphasis / "everything else"
BLUE_LIGHT = "#84b9f3"       # forecast tint (ordinal-safe step 250)
DARK_RED, AMBER = "#b3261e", "#f2a600"
GOOD_TXT, BAD_TXT = "#006c10", "#b3261e"
SEQ = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
SEQ_CMAP = LinearSegmentedColormap.from_list("seq_blue", SEQ)
DIV_CMAP = LinearSegmentedColormap.from_list("div", ["#c0392b", "#f1948a", "#efefef", "#84b9f3", "#1757ac"])

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": BASE,
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "axes.titlesize": 10,
    "text.parse_math": False,  # "$" is currency here, never mathtext
})


# ---------------------------------------------------------------- formatting
def money(v, cur="$", dec=None):
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e6:
        return f"{sign}{cur}{a / 1e6:.{2 if dec is None else dec}f}M"
    if a >= 1e4 or (a >= 1e3 and dec is not None and dec > 0):
        return f"{sign}{cur}{a / 1e3:.{1 if dec is None else dec}f}K"
    return f"{sign}{cur}{a:,.{0 if dec is not None else 2}f}"


def num(v, dec=0):
    a = abs(v)
    if a >= 1e6:
        return f"{v / 1e6:.2f}M"
    if a >= 1e4:
        return f"{v / 1e3:.1f}K"
    return f"{v:,.{dec}f}"


def pct(v, dec=1):
    return f"{v * 100:.{dec}f}%"


def signed_pct(v, dec=1):
    return f"{'+' if v >= 0 else ''}{v * 100:.{dec}f}%"


def k_axis(ax, axis="y", cur=""):
    from matplotlib.ticker import FuncFormatter

    def f(v, _):
        lim = max(abs(x) for x in (ax.get_ylim() if axis == "y" else ax.get_xlim()))
        sg, a = ("-" if v < 0 else ""), abs(v)
        if a < 1e-9:
            return f"{cur}0"
        if lim >= 2e6:
            return f"{sg}{cur}{a / 1e6:.1f}M"
        if lim >= 1e4:
            return f"{sg}{cur}{a / 1e3:.0f}K"
        return f"{sg}{cur}{a:,.0f}"
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(FuncFormatter(f))


def pct_axis(ax, axis="y", dec=0):
    from matplotlib.ticker import FuncFormatter
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(FuncFormatter(lambda v, _: f"{v * 100:.{dec}f}%"))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, title, subtitle, watermark_tool, source_note):
        self.fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
        self.fig.patch.set_facecolor(PAGE)
        bg = self.fig.add_axes([0, 0, 1, 1])
        bg.set_xlim(0, W)
        bg.set_ylim(H, 0)
        bg.axis("off")
        bg.set_zorder(-10)
        self.bg = bg
        # title bar
        self.box(0, 0, W, 58, fc=SURFACE, ec="none", r=0)
        bg.plot([0, W], [58, 58], color=BORDER, lw=1)
        bg.add_patch(FancyBboxPatch((24, 19), 6, 20, boxstyle="round,pad=0,rounding_size=2", fc=BLUE, ec="none"))
        self.text(40, 29, title, size=15.5, weight="bold", va="center")
        self.text(W - 24, 29, subtitle, size=9, color=INK2, ha="right", va="center")
        # footer
        self.text(24, H - 14, source_note, size=7.5, color=INK3, va="center")
        self.text(W - 24, H - 14,
                  f"Design mockup - synthetic sample data - not a {watermark_tool} screenshot",
                  size=7.5, color=INK3, ha="right", va="center", style="italic")

    # primitives (logical px, origin top-left)
    def box(self, x, y, w, h, fc=SURFACE, ec=BORDER, r=8, lw=1, z=0):
        p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}" if r else "square,pad=0",
                           fc=fc, ec=ec, lw=lw, zorder=z)
        self.bg.add_patch(p)
        return p

    def text(self, x, y, s, size=9, color=INK, ha="left", va="baseline", weight="normal", **kw):
        return self.bg.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, fontweight=weight, **kw)

    def measure(self, t):
        """Rendered width of a text artist in logical px (figure dpi 100 = 1 px per logical px)."""
        r = self.fig.canvas.get_renderer()
        return t.get_window_extent(renderer=r).width * 100 / self.fig.dpi

    def pills(self, x, y, items, h=26, gap=8):
        """Filter controls as plain pills: [(label, value), ...]. Returns end x."""
        for label, value in items:
            t1 = self.text(x + 12, y + h / 2, f"{label}:", size=8.5, color=INK2, va="center", zorder=2)
            lw = self.measure(t1)
            t2 = self.text(x + 17 + lw, y + h / 2, value, size=8.5, color=INK, va="center", weight="bold", zorder=2)
            w = 29 + lw + self.measure(t2)
            self.box(x, y, w, h, fc=SURFACE, ec=BORDER, r=h / 2, z=1)
            x += w + gap
        return x

    def rail(self, x, y, w, h, groups):
        """Left filter rail: [(label, value), ...] stacked."""
        self.box(x, y, w, h)
        self.text(x + 14, y + 24, "Filters", size=10, weight="bold", va="center")
        cy = y + 48
        for label, value in groups:
            self.text(x + 14, cy, label, size=8, color=INK2, va="center")
            self.box(x + 12, cy + 9, w - 24, 24, fc=PAGE, ec=BORDER, r=12)
            self.text(x + 24, cy + 21, value, size=8.5, va="center")
            self.text(x + w - 24, cy + 21, "v", size=7, color=INK3, va="center", ha="right")
            cy += 58

    def kpi(self, x, y, w, h, label, value, sub=None, sub_color=INK2, value_size=19, note=None):
        self.box(x, y, w, h)
        self.text(x + 14, y + 22, label, size=8.5, color=INK2, va="center")
        self.text(x + 14, y + 22 + (h - 22) * 0.45, value, size=value_size, weight="bold", va="center")
        if sub:
            self.text(x + 14, y + h - 14, sub, size=8, color=sub_color, va="center")
        if note:
            self.text(x + w - 12, y + 22, note, size=7, color=INK3, va="center", ha="right", style="italic")

    def panel(self, x, y, w, h, title, subtitle=None, pad=(60, 56, 20, 34), axes=True):
        """Card with a message title; returns a matplotlib axes inside it (or None)."""
        self.box(x, y, w, h)
        self.text(x + 14, y + 22, title, size=10.5, weight="bold", va="center")
        if subtitle:
            self.text(x + 14, y + 39, subtitle, size=8, color=INK2, va="center")
        if not axes:
            return None
        l, t, r, b = pad
        ax = self.fig.add_axes([(x + l) / W, 1 - (y + h - b) / H, (w - l - r) / W, (h - t - b) / H])
        style_ax(ax)
        return ax

    def legend(self, x, y, items, kind="sq", gap=18):
        for label, color in items:
            if kind == "line":
                self.bg.plot([x, x + 16], [y, y], color=color, lw=2, solid_capstyle="round")
                x += 22
            elif kind == "dash":
                self.bg.plot([x, x + 16], [y, y], color=color, lw=2, ls=(0, (3, 2)))
                x += 22
            else:
                self.bg.add_patch(FancyBboxPatch((x, y - 5), 10, 10, boxstyle="round,pad=0,rounding_size=2",
                                                 fc=color, ec="none"))
                x += 15
            t = self.text(x, y, label, size=8, color=INK2, va="center")
            x += 6.0 * len(label) + gap
        return x

    def table(self, x, y, w, cols, rows, widths, aligns=None, row_h=24, hdr_h=26, size=8.5, cell_style=None):
        """Plain table. cell_style(ri, ci, value) -> dict(color=, weight=, bg=) or None."""
        aligns = aligns or ["left"] * len(cols)
        tot = sum(widths)
        xs = [x]
        for wd in widths[:-1]:
            xs.append(xs[-1] + w * wd / tot)
        cw = [w * wd / tot for wd in widths]
        for ci, c in enumerate(cols):
            tx = xs[ci] + (cw[ci] - 6 if aligns[ci] == "right" else 6)
            self.text(tx, y + hdr_h / 2, c, size=size - 0.5, color=INK2, weight="bold", va="center", ha=aligns[ci])
        self.bg.plot([x, x + w], [y + hdr_h, y + hdr_h], color=BASE, lw=1)
        cy = y + hdr_h
        for ri, row in enumerate(rows):
            for ci, v in enumerate(row):
                st = (cell_style(ri, ci, v) if cell_style else None) or {}
                if st.get("bg"):
                    self.box(xs[ci] + 2, cy + 3, cw[ci] - 4, row_h - 6, fc=st["bg"], ec="none", r=3)
                tx = xs[ci] + (cw[ci] - 6 if aligns[ci] == "right" else 6)
                self.text(tx, cy + row_h / 2, str(v), size=size, color=st.get("color", INK), va="center",
                          ha=aligns[ci], weight=st.get("weight", "normal"))
            cy += row_h
            self.bg.plot([x, x + w], [cy, cy], color=GRID, lw=0.8)
        return cy

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(path, dpi=100 * SCALE, facecolor=PAGE)
        plt.close(self.fig)
        print(f"wrote {path.name}")


def style_ax(ax, grid="y"):
    ax.set_facecolor("none")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(BASE)
    ax.tick_params(length=0, pad=4)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.8)
        ax.set_axisbelow(True)


def _px_to_data(ax, px):
    """Return (dx, dy) data units equal to px logical pixels (limits must be final)."""
    inv = ax.transData.inverted()
    a = inv.transform((0, 0))
    b = inv.transform((px, px))
    return abs(b[0] - a[0]), abs(b[1] - a[1])


def rbar(ax, pos, base, end, thick, color, orient="v", r_px=4, z=3, alpha=1.0):
    """Bar with 4px rounded data-end, square at the baseline. thick in data units."""
    if end == base:
        return
    rx, ry = _px_to_data(ax, r_px)
    if orient == "v":
        x0, x1 = pos - thick / 2, pos + thick / 2
        s = 1 if end > base else -1
        rx = min(rx, thick / 2)
        ry = min(ry, abs(end - base))
        verts = [(x0, base), (x0, end - s * ry), (x0, end), (x0 + rx, end), (x1 - rx, end), (x1, end),
                 (x1, end - s * ry), (x1, base), (x0, base)]
    else:
        y0, y1 = pos - thick / 2, pos + thick / 2
        s = 1 if end > base else -1
        ry = min(ry, thick / 2)
        rx = min(rx, abs(end - base))
        verts = [(base, y0), (end - s * rx, y0), (end, y0), (end, y0 + ry), (end, y1 - ry), (end, y1),
                 (end - s * rx, y1), (base, y1), (base, y0)]
    codes = [MPath.MOVETO, MPath.LINETO, MPath.CURVE3, MPath.CURVE3, MPath.LINETO, MPath.CURVE3, MPath.CURVE3,
             MPath.LINETO, MPath.CLOSEPOLY]
    ax.add_patch(PathPatch(MPath(verts, codes), fc=color, ec="none", zorder=z, alpha=alpha))


def thick_px(ax, px, orient="v"):
    dx, dy = _px_to_data(ax, px)
    return dx if orient == "v" else dy


def bars(ax, cats, vals, color=BLUE, orient="v", max_px=24, slot_frac=0.6, colors=None, labels=None,
         label_fmt=None, label_size=8.5, lim=None):
    """Simple bar chart with capped thickness, rounded ends and selective labels."""
    n = len(cats)
    pos = np.arange(n)
    vmin = min(0, min(vals))
    vmax = max(0, max(vals))
    span = vmax - vmin if vmax > vmin else 1
    if orient == "v":
        ax.set_xlim(-0.6, n - 0.4)
        ax.set_ylim(*(lim or (vmin - (0.08 * span if vmin < 0 else 0), vmax + 0.14 * span)))
        ax.set_xticks(pos, cats)
    else:
        ax.set_ylim(n - 0.4, -0.6)
        ax.set_xlim(*(lim or (vmin - (0.12 * span if vmin < 0 else 0), vmax + 0.18 * span)))
        ax.set_yticks(pos, cats)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRID, lw=0.8)
    t = min(slot_frac, thick_px(ax, max_px, orient))
    for i, v in enumerate(vals):
        c = colors[i] if colors else color
        rbar(ax, i, 0, v, t, c, orient)
        if label_fmt and (labels is None or labels[i]):
            s = label_fmt(v)
            if orient == "v":
                ax.text(i, v + (0.02 * span if v >= 0 else -0.02 * span), s, ha="center",
                        va="bottom" if v >= 0 else "top", fontsize=label_size, color=INK)
            else:
                ax.text(v + (0.015 * span if v >= 0 else -0.015 * span), i, s, va="center",
                        ha="left" if v >= 0 else "right", fontsize=label_size, color=INK)
    return t


def end_dot(ax, x, y, color):
    ax.plot([x], [y], "o", ms=8.5, mfc=color, mec=SURFACE, mew=2, zorder=5)


def line(ax, x, y, color=BLUE, ls="-", lw=2, z=4, label=None):
    return ax.plot(x, y, color=color, lw=lw, ls=ls, solid_capstyle="round", solid_joinstyle="round", zorder=z,
                   label=label)


def heat(ax, data, row_labels, col_labels, cmap=SEQ_CMAP, vmin=None, vmax=None, fmt=None, size=7.5, gap=2,
         mask=None):
    """Heatmap with 2px surface gaps; text ink chosen by cell luminance."""
    data = np.asarray(data, dtype=float)
    m = np.ma.masked_invalid(data)
    vmin = np.nanmin(data) if vmin is None else vmin
    vmax = np.nanmax(data) if vmax is None else vmax
    ax.pcolormesh(m, cmap=cmap, vmin=vmin, vmax=vmax, edgecolors=SURFACE, linewidth=gap)
    ax.set_xlim(0, data.shape[1])
    ax.set_ylim(data.shape[0], 0)
    ax.set_xticks(np.arange(data.shape[1]) + 0.5, col_labels)
    ax.set_yticks(np.arange(data.shape[0]) + 0.5, row_labels)
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    if fmt:
        for i in range(data.shape[0]):
            for j in range(data.shape[1]):
                v = data[i, j]
                if np.isnan(v):
                    continue
                frac = (v - vmin) / (vmax - vmin) if vmax > vmin else 0
                ax.text(j + 0.5, i + 0.5, fmt(v), ha="center", va="center", fontsize=size,
                        color="#ffffff" if frac > 0.55 else INK)


def seg_bar(cv, x, y, w, h, parts, fmt=lambda v, s: f"{s * 100:.0f}%", gap=2):
    """Tall segmented bar (one whole split in parts): [(label, value, color), ...]."""
    tot = sum(p[1] for p in parts)
    cx = x
    for label, v, c in parts:
        pw = w * v / tot
        if pw <= 0:
            continue
        cv.box(cx, y, max(pw - gap, 1), h, fc=c, ec="none", r=4)
        s = fmt(v, v / tot)
        if pw > 7 * len(s) + 12:
            ink = "#0b0b0b" if c in (YELLOW, AMBER, "#fbb315") else "#ffffff"
            cv.text(cx + 8, y + h / 2, s, size=8.5, color=ink, va="center", weight="bold")
        cx += pw
# ============================================================================
# end of mockup kit
# ============================================================================

np.random.seed(42)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = "Source: synthetic taxi-style sample (data/sample/*.csv) -> src/sql/lakehouse + tests/sql/kpi_views_duckdb.sql in DuckDB (batch 1)"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def load():
    spec = importlib.util.spec_from_file_location("validate", ROOT / "tests" / "validate.py")
    v = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v)
    con = duckdb.connect()
    for s in v.SPARK_SHIMS:
        con.execute(s)
    v.run_file(con, "00_ddl_lakehouse.sql", {})
    sample = ROOT / "data" / "sample"
    for t, f in [("bronze_trips", "trips_sample.csv"), ("bronze_taxi_zone_lookup", "taxi_zone_lookup_sample.csv"),
                 ("bronze_fleet_trip_log", "fleet_trip_log_sample.csv"), ("bronze_fleet_shift", "fleet_shift_sample.csv")]:
        v.ingest(con, t, sample / f, "b0001", "2024-01-15 02:00:00")
    for f in v.PIPELINE[1:]:
        v.run_file(con, f, {"watermark_ts": "1900-01-01 00:00:00"})
    v.run_file(con, "kpi_views_duckdb.sql", {}, folder=ROOT / "tests" / "sql")
    q = lambda sql: con.execute(sql).df()  # noqa: E731
    d = {
        "daily": q("SELECT * FROM rpt_vw_kpi_daily ORDER BY calendar_date"),
        "trips": q("""SELECT f.*, z.borough, z.zone_name, h.day_part, d.calendar_date, d.day_of_week_iso,
                             pt.payment_type_name, pt.is_card
                      FROM gold_fact_trip f
                      JOIN gold_dim_zone z ON z.location_key = f.pickup_location_key
                      JOIN gold_dim_hour h ON h.hour_of_day = f.pickup_hour
                      JOIN gold_dim_date d ON d.date_key = f.pickup_date_key
                      JOIN gold_dim_payment_type pt ON pt.payment_type_key = f.payment_type_key"""),
        "zones": q("SELECT * FROM gold_dim_zone"),
        "driver": q("SELECT * FROM rpt_vw_driver_performance"),
        "drv_daily": q("""SELECT a.*, dr.driver_id FROM gold_agg_driver_daily a
                          JOIN gold_dim_driver dr ON dr.driver_key = a.driver_key WHERE a.driver_key <> -1"""),
        "util": q("SELECT * FROM rpt_vw_vehicle_utilization ORDER BY calendar_date, vehicle_id"),
        "peak": q("SELECT * FROM rpt_vw_peak_demand"),
        "quar": int(q("SELECT COUNT(*) AS n FROM silver_trips_quarantine").n[0]),
        "cost": q("SELECT * FROM cfg_cost_assumption"),
    }
    for k_ in ("daily", "driver", "util", "peak"):
        for c in d[k_].columns:
            if d[k_][c].dtype == object:
                try:
                    d[k_][c] = pd.to_numeric(d[k_][c])
                except (ValueError, TypeError):
                    pass
    num_cols = ["operator_revenue", "estimated_profit", "estimated_cost", "fare_amount", "extra_amount", "tip_amount",
                "trip_distance_mi", "trip_duration_min", "gross_amount"]
    for c in num_cols:
        d["trips"][c] = d["trips"][c].astype(float)
    for c in ("operator_revenue", "estimated_profit", "estimated_cost", "gross_amount", "revenue_per_trip",
              "est_profit_margin", "card_tip_rate"):
        d["daily"][c] = d["daily"][c].astype(float)
    for c in ("utilization_pct", "shift_minutes", "engaged_minutes"):
        d["util"][c] = d["util"][c].astype(float)
    d["peak"]["avg_trips_per_day"] = d["peak"]["avg_trips_per_day"].astype(float)
    for c in ("operator_revenue", "revenue_per_engaged_hour", "tip_rate", "estimated_profit"):
        d["driver"][c] = d["driver"][c].astype(float)
    for c in ("operator_revenue", "engaged_minutes", "tip_amount", "fare_amount"):
        d["drv_daily"][c] = d["drv_daily"][c].astype(float)
    return d


def frame(title, page, d):
    cv = Canvas(f"Transportation Analytics - {title}", f"Page {page} of 5", "Power BI", SRC)
    dd = d["daily"]
    cv.pills(24, 70, [("Date range", f"{dd.calendar_date.min():%d %b} - {dd.calendar_date.max():%d %b %Y}"),
                      ("Borough", "All"), ("Vendor", "All")])
    cv.text(W - 24, 83, "Last load: batch b0001 (synthetic)", size=8.5, color=INK2, ha="right", va="center")
    return cv


def cards(cv, items, y=108, h=92):
    x, w = 24, (1552 - (len(items) - 1) * 12) / len(items)
    for it in items:
        lab, val, sub = it[:3]
        note = it[3] if len(it) > 3 else None
        cv.kpi(x, y, w, h, lab, val, sub, note=note)
        x += w + 12


# ------------------------------------------------------------------ page 1
def executive(d):
    dd, t = d["daily"], d["trips"]
    rev, prof, n = dd.operator_revenue.sum(), dd.estimated_profit.sum(), int(dd.trip_count.sum())
    cov = (t.driver_key != -1).mean()
    cv = frame("Executive Overview", 1, d)
    cards(cv, [("Trips", f"{n:,}", f"{n / len(dd):.1f} per day over {len(dd)} days"),
               ("Operator revenue", money(rev, dec=2), "Fare + extra + tip (no taxes/tolls)"),
               ("Revenue per trip", money(rev / n), "Ratio of sums"),
               ("Est. profit", money(prof, dec=2), "Revenue - illustrative cost", "estimated"),
               ("Est. profit margin", pct(prof / rev), "Assumption-driven cost model", "estimated"),
               ("Telematics coverage", pct(cov), f"{int((t.driver_key == -1).sum())} trips with Unknown driver")])
    ax = cv.panel(24, 212, 1552, 316, "Revenue and estimated profit by day",
                  "Columns = operator revenue; line = estimated profit (illustrative cost assumptions); one USD axis",
                  pad=(64, 58, 24, 52))
    xs = np.arange(len(dd))
    ax.set_xlim(-0.6, len(dd) - 0.4)
    ax.set_ylim(0, dd.operator_revenue.max() * 1.18)
    tk = thick_px(ax, 30)
    for i, v in enumerate(dd.operator_revenue):
        rbar(ax, i, 0, v, tk, "#9dc8f7")
    line(ax, xs, dd.estimated_profit, BLUE)
    imax = int(dd.operator_revenue.idxmax())
    ax.text(imax, dd.operator_revenue.max() * 1.02, money(dd.operator_revenue.max()), ha="center", va="bottom",
            fontsize=8)
    end_dot(ax, xs[-1], dd.estimated_profit.iloc[-1], BLUE)
    ax.text(xs[-1] + 0.25, dd.estimated_profit.iloc[-1], money(dd.estimated_profit.iloc[-1]), va="center", fontsize=8)
    ax.set_xticks(xs, [f"{pd.Timestamp(c):%a %d}" for c in dd.calendar_date])
    k_axis(ax, cur="$")
    cv.legend(88, 212 + 316 - 16, [("Operator revenue", "#9dc8f7")])
    cv.legend(260, 212 + 316 - 16, [("Est. profit (illustrative cost)", BLUE)], kind="line")
    bb = t.groupby("borough").operator_revenue.sum().sort_values(ascending=False)
    ax = cv.panel(24, 540, 764, 330, f"{bb.index[0]} generates most pickup revenue",
                  "Operator revenue by pickup borough", pad=(120, 56, 30, 30))
    bars(ax, list(bb.index), list(bb.values), orient="h", color=BLUE, label_fmt=lambda v: money(v, dec=1), max_px=24)
    k_axis(ax, "x", cur="$")
    fare, extra, tip = t.fare_amount.sum(), t.extra_amount.sum(), t.tip_amount.sum()
    cv.panel(800, 540, 776, 330, f"Fares are {pct(fare / (fare + extra + tip), 0)} of operator revenue",
             "Revenue mix: fare / extra / tip (100%)", axes=False)
    parts = [("Fare", fare, BLUE), ("Extra", extra, ORANGE), ("Tip", tip, AQUA)]
    seg_bar(cv, 816, 640, 744, 28, parts)
    y = 712
    for lab, v, c in parts:
        cv.box(816, y - 5, 10, 10, fc=c, ec="none", r=2)
        cv.text(834, y, lab, size=9.5, va="center")
        cv.text(1060, y, money(v, dec=2), size=9.5, va="center", ha="right")
        cv.text(1140, y, pct(v / (fare + extra + tip)), size=9.5, va="center", ha="right", color=INK2)
        y += 34
    card = t[t.is_card]
    cv.text(1180, 712, "Card tip rate", size=8.5, color=INK2, va="center")
    cv.text(1180, 740, pct(card.tip_amount.sum() / card.fare_amount.sum()), size=16, weight="bold", va="center")
    cv.text(1180, 768, "tips / card fares", size=8, color=INK3, va="center")
    cv.save(HERE / "pbi_mock_01_executive_overview.png")


# ------------------------------------------------------------------ page 2
def drivers(d):
    dr = d["driver"].groupby("driver_id").agg(trips=("trip_count", "sum"), rev=("operator_revenue", "sum"),
                                              prof=("estimated_profit", "sum")).reset_index()
    dd = d["drv_daily"]
    agg = dd.groupby("driver_id").agg(eng=("engaged_minutes", "sum"), tip=("tip_amount", "sum"),
                                      fare=("fare_amount", "sum"), days=("pickup_date_key", "nunique"))
    dr = dr.merge(agg, on="driver_id")
    dr["rph"] = dr.rev / (dr.eng / 60)
    dr["tip_rate"] = dr.tip / dr.fare
    dr = dr.sort_values("rph", ascending=False).reset_index(drop=True)
    dr["rank"] = np.arange(1, len(dr) + 1)
    trips_known = dd.trip_count.sum()
    driver_days = dd.groupby("pickup_date_key").driver_id.nunique().sum()
    t = d["trips"]
    card = t[t.is_card]
    cv = frame("Driver Performance", 2, d)
    cards(cv, [("Active drivers", f"{len(dr)}", "Unknown driver (-1) excluded"),
               ("Revenue per engaged hour", money(dr.rev.sum() / (dr.eng.sum() / 60)), "Ratio of sums, known drivers"),
               ("Trips per driver per day", f"{trips_known / driver_days:.2f}", f"{int(trips_known)} trips / {int(driver_days)} driver-days"),
               ("Card tip rate", pct(card.tip_amount.sum() / card.fare_amount.sum()), "Tips / fares on card trips")])
    top = dr.head(12)
    cv.panel(24, 212, 800, 658, "Driver league table", "Top 12 by revenue per engaged hour (synthetic driver IDs)",
             axes=False)
    rows = [[r.driver_id, f"{int(r.trips)}", money(r.rev), money(r.rph), pct(r.tip_rate), f"{r.rank}"]
            for r in top.itertuples()]
    vmax, vmin = dr.rph.max(), dr.rph.min()

    def st(ri, ci, v):
        if ci == 3:
            f = (top.rph.iloc[ri] - vmin) / (vmax - vmin)
            idx = int(round(1 + f * 4))
            return {"bg": SEQ[idx], "color": "#ffffff" if idx >= 4 else INK, "weight": "bold"}
        return None
    cv.table(40, 262, 768, ["Driver", "Trips", "Revenue", "Rev / engaged hr", "Tip %", "Rank"], rows,
             [1, 0.8, 1, 1.2, 0.8, 0.6], ["left", "right", "right", "right", "right", "right"], row_h=44, size=9.5,
             cell_style=st)
    ax = cv.panel(836, 212, 740, 320, "Revenue rises with engaged hours",
                  "Engaged hours (x) vs revenue (y); size = trips", pad=(64, 58, 24, 40))
    ax.scatter(dr.eng / 60, dr.rev, s=20 + dr.trips * 8, color=BLUE, alpha=0.8, edgecolors=SURFACE, linewidths=1.5,
               zorder=4)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_xlabel("Engaged hours", fontsize=8)
    k_axis(ax, cur="$")
    b = dr.loc[dr.rev.idxmax()]
    ax.annotate(f"{b.driver_id}: {money(b.rev)}", (b.eng / 60, b.rev), xytext=(-10, 8), textcoords="offset points",
                ha="right", fontsize=8)
    edges = np.arange(np.floor(dr.rph.min() / 10) * 10, np.ceil(dr.rph.max() / 10) * 10 + 10, 10)
    ax = cv.panel(836, 544, 740, 326, f"Half of drivers earn under {money(dr.rph.median())} per engaged hour",
                  "Distribution of revenue per engaged hour (drivers per $10 band)", pad=(56, 58, 24, 40))
    cnt, _ = np.histogram(dr.rph, bins=edges)
    labs = [f"${int(a)}" for a in edges[:-1]]
    bars(ax, labs, list(cnt), color=BLUE, max_px=36, slot_frac=0.8, label_fmt=lambda v: f"{int(v)}" if v else "")
    ax.set_xlabel("Band start (USD per engaged hour)", fontsize=8)
    mode_band = labs[int(np.argmax(cnt))]
    cv.save(HERE / "pbi_mock_02_driver_performance.png")
    return mode_band, dr


# ------------------------------------------------------------------ page 3
def fleet(d):
    u = d["util"].copy()
    u["calendar_date"] = pd.to_datetime(u.calendar_date)
    util = u.engaged_minutes.sum() / u.shift_minutes.sum()
    cv = frame("Fleet Utilization", 3, d)
    cards(cv, [("Active vehicles", f"{u.vehicle_id.nunique()}", f"{len(u)} vehicle shifts"),
               ("Vehicle utilization", pct(util), "Engaged / shift hours (ratio of sums)"),
               ("Shift hours", f"{u.shift_minutes.sum() / 60:,.0f}", "Scheduled fleet hours"),
               ("Engaged shift hours", f"{u.engaged_minutes.sum() / 60:,.1f}", "Hours with a passenger")])
    piv = u.pivot_table(index="vehicle_id", columns="calendar_date", values="utilization_pct", aggfunc="mean")
    ax = cv.panel(24, 212, 1552, 330, f"Vehicles carry passengers only {pct(util)} of shift time; best day-cell {piv.max().max() * 100:.0f}%",
                  "Vehicle utilization % (engaged / shift minutes) by vehicle and day; blank = no shift", pad=(64, 58, 24, 30))
    heat(ax, piv.values, list(piv.index), [f"{c:%d}" for c in piv.columns], vmin=0, fmt=lambda v: f"{v * 100:.0f}",
         size=7)
    ax.tick_params(labelsize=7.5)
    vu = u.groupby("vehicle_id").agg(e=("engaged_minutes", "sum"), s=("shift_minutes", "sum"))
    vu["u"] = vu.e / vu.s
    bot = vu.sort_values("u").head(10)
    ax = cv.panel(24, 554, 764, 316, "Bottom 10 vehicles by utilization", "Engaged / shift hours, whole period",
                  pad=(64, 56, 40, 26))
    bars(ax, list(bot.index), list(bot.u), orient="h", color=NEUTRAL, label_fmt=lambda v: pct(v), max_px=16)
    pct_axis(ax, "x", dec=1)
    du = u.groupby("calendar_date").agg(e=("engaged_minutes", "sum"), s=("shift_minutes", "sum"))
    du["u"] = du.e / du.s
    du["r"] = du.e.rolling(7, min_periods=7).sum() / du.s.rolling(7, min_periods=7).sum()
    ax = cv.panel(800, 554, 776, 316, "Utilization trend", "Daily utilization and trailing 7-day ratio",
                  pad=(56, 56, 60, 40))
    xs = np.arange(len(du))
    line(ax, xs, du.u, NEUTRAL, lw=1.5)
    ok = du.r.notna().to_numpy()
    line(ax, xs[ok], du.r[ok], BLUE)
    end_dot(ax, xs[-1], du.r.iloc[-1], BLUE)
    ax.text(xs[-1] + 0.3, du.r.iloc[-1], pct(du.r.iloc[-1]), va="center", fontsize=8)
    ax.set_xlim(-0.4, len(du) - 0.4)
    ax.set_ylim(0, du.u.max() * 1.3)
    ax.set_xticks(xs[::2], [f"{c:%d %b}" for c in du.index][::2])
    pct_axis(ax, dec=1)
    cv.legend(860, 554 + 316 - 14, [("Daily", NEUTRAL), ("Trailing 7-day", BLUE)], kind="line")
    cv.save(HERE / "pbi_mock_03_fleet_utilization.png")


# ------------------------------------------------------------------ page 4
def demand(d):
    pk, t, dd = d["peak"], d["trips"], d["daily"]
    hourly = t.groupby("pickup_hour").size().reindex(range(24), fill_value=0)
    peak_h = int(hourly.idxmax())
    cv = frame("Demand and Peak Hours", 4, d)
    cards(cv, [("Avg trips per day", f"{len(t) / len(dd):.1f}", f"{len(t)} trips / {len(dd)} days"),
               ("Peak hour", f"{peak_h:02d}:00", "Hour with the most pickups"),
               ("Peak hour share", pct(hourly.max() / hourly.sum()), f"{int(hourly.max())} trips in that hour"),
               ("Avg trip duration", f"{t.trip_duration_min.mean():.1f} min",
                f"Avg distance {t.trip_distance_mi.mean():.2f} mi")])
    m = pk.pivot_table(index="day_of_week_iso", columns="hour_of_day", values="avg_trips_per_day").reindex(
        index=range(1, 8), columns=range(24))
    ax = cv.panel(24, 212, 1552, 344, f"Pickups peak at {peak_h:02d}:00; {t.day_part.value_counts().idxmax()} is the busiest day part",
                  "Average trips per day by weekday and pickup hour (each weekday occurs twice in the 14-day sample)",
                  pad=(64, 58, 24, 40))
    heat(ax, m.values, DAYS, [f"{h:02d}" for h in range(24)], vmin=0, fmt=lambda v: f"{v:.1f}" if v > 0 else "",
         size=7)
    ax.set_xlabel("Pickup hour", fontsize=8)
    z = d["zones"].set_index("location_key")
    pu = t.groupby("pickup_location_key").size()
    do = t.groupby("dropoff_location_key").size()
    zz = pd.DataFrame({"pu": pu, "do": do}).fillna(0)
    zz = zz[zz.index != -1]
    zz["name"] = [z.loc[k, "zone_name"] if k in z.index else str(k) for k in zz.index]
    zz = zz.sort_values("pu", ascending=False).head(8)
    ax = cv.panel(24, 568, 900, 302, "Pickups and drop-offs by zone (top 8 pickup zones)",
                  "Trip Count (pickup relationship) vs Dropoff Trip Count (inactive relationship)", pad=(130, 56, 30, 40))
    n = len(zz)
    ax.set_ylim(n - 0.4, -0.6)
    ax.set_xlim(0, max(zz.pu.max(), zz.do.max()) * 1.18)
    ax.set_yticks(range(n), zz.name)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, lw=0.8)
    tk = thick_px(ax, 10, "h")
    g = _px_to_data(ax, 2)[1]
    for i, r in enumerate(zz.itertuples()):
        rbar(ax, i - tk / 2 - g / 2, 0, r.pu, tk, BLUE, "h", r_px=3)
        rbar(ax, i + tk / 2 + g / 2, 0, r.do, tk, ORANGE, "h", r_px=3)
        ax.text(r.pu + 0.4, i - tk / 2, f"{int(r.pu)}", va="center", fontsize=7.5)
        ax.text(r.do + 0.4, i + tk / 2 + g, f"{int(r.do)}", va="center", fontsize=7.5)
    cv.legend(160, 568 + 302 - 14, [("Pickups", BLUE), ("Drop-offs", ORANGE)])
    order = ["Overnight", "AM peak", "Midday", "PM peak", "Evening"]
    dp = t.groupby("day_part").size()
    dp = dp.reindex([o for o in order if o in dp.index] + [o for o in dp.index if o not in order])
    ax = cv.panel(936, 568, 640, 302, "Trips by day part", "Pickups per day part, in time order (Hour dimension)",
                  pad=(110, 56, 30, 30))
    bars(ax, list(dp.index), list(dp.values), orient="h", color=BLUE, label_fmt=lambda v: f"{int(v)}", max_px=18)
    cv.save(HERE / "pbi_mock_04_demand_peak_hours.png")


def main():
    d = load()
    executive(d)
    drivers(d)
    fleet(d)
    demand(d)


if __name__ == "__main__":
    main()
