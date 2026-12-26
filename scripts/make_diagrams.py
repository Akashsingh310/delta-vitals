"""Regenerates docs/images/*.png. Needs matplotlib."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

BLUE, GREEN, AMBER, RED, GREY = "#dbe8fb", "#d8f0dd", "#ffedc2", "#ffd9d6", "#eceff3"


def canvas(title, height):
    fig, ax = plt.subplots(figsize=(10, height), dpi=150)
    ax.set_xlim(0, 100)
    ax.set_ylim(-1, height * 10)  # leave room for the bottom border
    ax.axis("off")
    ax.set_title(title, fontsize=15, fontweight="bold", loc="left")
    return fig, ax


def box(ax, x, y, w, h, text, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.5",
                                facecolor=color, edgecolor="#4a5568", linewidth=1))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=9.5)


def arrow(ax, start, end, style="-|>"):
    ax.annotate("", xy=end, xytext=start,
                arrowprops={"arrowstyle": style, "color": "#4a5568", "lw": 1.2})


def save(fig, name):
    fig.savefig(f"docs/images/{name}.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def architecture():
    fig, ax = canvas("Architecture", 6)
    box(ax, 8, 49, 36, 8, "Databricks notebook\ndiagnose() or HealthChecker", BLUE)
    box(ax, 56, 49, 36, 8, "Command line or CI\ndelta-vitals scan", BLUE)
    box(ax, 8, 36, 36, 8, "SparkAdapter\nuses your notebook session", GREY)
    box(ax, 56, 36, 36, 8, "SqlWarehouseAdapter\nservice principal or token", GREY)
    box(ax, 20, 23, 60, 8, "Read-only guard\nallows only SELECT, SHOW and DESCRIBE", RED)
    box(ax, 2, 10, 29, 8, "Table metadata\ntable list, detail, history", GREY)
    box(ax, 36, 10, 29, 8, "Rules\nfindings and status", GREEN)
    box(ax, 70, 10, 28, 8, "Report\ntext, JSON or HTML", GREEN)
    box(ax, 36, 0, 29, 6, "Growth snapshots (optional)", AMBER)
    box(ax, 70, 0, 28, 6, "AI explanation (optional)", AMBER)
    for x in (26, 74):
        arrow(ax, (x, 49), (x, 44))
        arrow(ax, (x, 36), (x, 31))
    arrow(ax, (25, 23), (25, 18))
    arrow(ax, (31, 14), (36, 14))
    arrow(ax, (65, 14), (70, 14))
    arrow(ax, (50.5, 10), (50.5, 6), "<|-|>")
    arrow(ax, (84, 10), (84, 6), "<|-|>")
    save(fig, "architecture")


def scan_flow():
    fig, ax = canvas("What happens to each object in a schema", 6)
    steps = [(48, "List objects\ninformation_schema, else SHOW TABLES"),
             (36, "View or non-Delta?"), (24, "DESCRIBE DETAIL\nsize, files, layout"),
             (12, "DESCRIBE HISTORY\nwrites, MERGE, OPTIMIZE, VACUUM"),
             (0, "Apply rules, assign status")]
    for y, text in steps:
        box(ax, 8, y, 44, 8, text, BLUE)
    for y, _ in steps[:-1]:
        arrow(ax, (30, y), (30, y - 4))
    for y, text, color in [(36, "SKIPPED with a reason", GREY),
                           (24, "If it fails: table marked ERROR,\nscan continues", RED),
                           (12, "If it fails: other checks still run,\n"
                            "but the table can't be OK", AMBER)]:
        box(ax, 62, y, 36, 8, text, color)
        arrow(ax, (52, y + 4), (62, y + 4))
    save(fig, "scan-flow")


def status():
    fig, ax = canvas("How a table gets its status (first match wins)", 6)
    rows = [("Table metadata could not be read", "ERROR", RED),
            ("Any HIGH finding\n1,000+ files averaging under 4 MiB", "NEEDS_ATTENTION", RED),
            ("Any WARNING finding\nfor example small files, VACUUM due\nor partitioned under 1 TiB",
             "REVIEW", AMBER),
            ("Some metadata is missing\nfor example no access to history", "PARTIAL", GREY),
            ("None of the above", "OK", GREEN)]
    for i, (rule, result, color) in enumerate(rows):
        y = 47 - i * 11.5
        box(ax, 4, y, 52, 9, rule, "white")
        box(ax, 66, y, 30, 9, result, color)
        arrow(ax, (56, y + 4.5), (66, y + 4.5))
        if i < 4:
            arrow(ax, (30, y), (30, y - 2.5))
    save(fig, "status-logic")


architecture()
scan_flow()
status()
