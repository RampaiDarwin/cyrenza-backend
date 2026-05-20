"""
Chart generation for embedding in artifacts (PDF/DOCX).
Uses matplotlib if available — gracefully degrades to None if not installed.

Chart types: bar, line, pie, scatter, horizontal_bar.
Data format: {labels: [...], datasets: [{name, values: [...]}], title}
"""

from __future__ import annotations

import io

import structlog

logger = structlog.get_logger(__name__)


def generate_chart(
    chart_type: str,
    data: dict,
    options: dict | None = None,
) -> bytes | None:
    """
    Generate a chart as PNG bytes.
    Returns None if matplotlib not available or generation fails.

    Args:
        chart_type: bar | line | pie | scatter | horizontal_bar
        data: {
            "labels": ["Q1", "Q2", "Q3", "Q4"],
            "datasets": [{"name": "Revenue", "values": [100, 200, 300, 400]}],
            "title": "Quarterly Revenue"
        }
        options: {
            "width": 800, "height": 500,
            "primary_color": "#1a73e8",
            "x_label": "Quarter", "y_label": "USD ($)"
        }

    Returns:
        PNG bytes or None
    """
    try:
        import matplotlib
        matplotlib.use("Agg")  # Non-interactive backend
        import matplotlib.pyplot as plt
    except ImportError:
        logger.debug("matplotlib_not_installed_chart_skipped")
        return None

    try:
        opts = options or {}
        width = opts.get("width", 800) / 100
        height = opts.get("height", 500) / 100
        primary_color = opts.get("primary_color", "#1a73e8")

        # Phase G.2 batch 2 (2026-05-17) — render at 300 DPI for
        # print + retina display quality. The 100 DPI pre-G.2-batch-2
        # default looked blurry when embedded in a PDF reader at
        # 100% zoom. Render-time bump only; figure dimensions stay
        # the same so layout is unchanged.
        fig, ax = plt.subplots(figsize=(width, height), dpi=300)

        labels = data.get("labels", [])
        datasets = data.get("datasets", [])
        title = data.get("title", "")

        if not labels or not datasets:
            plt.close(fig)
            return None

        if chart_type == "bar":
            x = range(len(labels))
            bar_width = 0.8 / max(len(datasets), 1)
            for i, ds in enumerate(datasets):
                offset = (i - len(datasets) / 2 + 0.5) * bar_width
                ax.bar(
                    [pos + offset for pos in x],
                    ds.get("values", []),
                    bar_width,
                    label=ds.get("name", f"Series {i + 1}"),
                    color=primary_color if i == 0 else None,
                )
            ax.set_xticks(list(x))
            ax.set_xticklabels(labels, rotation=45 if len(labels) > 6 else 0, ha="right")
            if len(datasets) > 1:
                ax.legend()

        elif chart_type == "horizontal_bar":
            for i, ds in enumerate(datasets):
                ax.barh(
                    labels, ds.get("values", []),
                    label=ds.get("name", f"Series {i + 1}"),
                    color=primary_color if i == 0 else None,
                )
            if len(datasets) > 1:
                ax.legend()

        elif chart_type == "line":
            for i, ds in enumerate(datasets):
                ax.plot(
                    labels, ds.get("values", []),
                    marker="o", linewidth=2,
                    label=ds.get("name", f"Series {i + 1}"),
                    color=primary_color if i == 0 else None,
                )
            ax.legend()

        elif chart_type == "pie":
            values = datasets[0].get("values", [])
            ax.pie(values, labels=labels, autopct="%1.1f%%", startangle=90)
            ax.axis("equal")

        elif chart_type == "scatter":
            for i, ds in enumerate(datasets):
                values = ds.get("values", [])
                ax.scatter(
                    range(len(values)), values, s=80,
                    label=ds.get("name", f"Series {i + 1}"),
                    color=primary_color if i == 0 else None,
                )
            ax.legend()

        else:
            logger.warning("chart_unknown_type", chart_type=chart_type)
            plt.close(fig)
            return None

        if title:
            ax.set_title(title, fontsize=14, fontweight="bold")
        if opts.get("x_label"):
            ax.set_xlabel(opts["x_label"])
        if opts.get("y_label"):
            ax.set_ylabel(opts["y_label"])

        ax.grid(True, linestyle="--", alpha=0.3)
        plt.tight_layout()

        buf = io.BytesIO()
        # Phase G.2 batch 2 — 300 DPI render keeps the bumped figure
        # quality through serialisation (the savefig DPI overrides
        # the figure DPI on the output bytes).
        plt.savefig(buf, format="png", dpi=300, bbox_inches="tight")
        plt.close(fig)
        return buf.getvalue()

    # rationale: chart rendering best-effort; failure degrades to a text summary rather than breaking the artifact
    except Exception as e:
        logger.warning("chart_generation_failed", chart_type=chart_type, error=str(e)[:200])
        try:
            plt.close("all")
        # rationale: chart rendering best-effort; failure degrades to a text summary rather than breaking the artifact
        except Exception:
            pass
        return None
