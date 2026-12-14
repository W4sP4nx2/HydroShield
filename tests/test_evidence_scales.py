import pytest

from hydroshield.evaluation import evidence_figures


def test_window_coverage_bars_share_a_full_percentage_scale(tmp_path, monkeypatch):
    def inspect_plot(fig, _path, _caption, _source):
        try:
            ax, = fig.axes
            assert ax.get_xlim() == (0.0, 1.0)
            assert [patch.get_x() for patch in ax.patches] == pytest.approx(
                [0, .75, .875, 0, .5]
            )
            assert [patch.get_width() for patch in ax.patches] == pytest.approx(
                [.75, .125, .125, .5, .5]
            )
            assert ax.get_xticks() == pytest.approx([0, .25, .50, .75, 1])
            assert [label.get_text() for label in ax.get_xticklabels()] == [
                "0%", "25%", "50%", "75%", "100%"
            ]
            assert ax.get_xlabel() == "Share of scheduled windows"
        finally:
            evidence_figures.plt.close(fig)

    monkeypatch.setattr(evidence_figures, "_save", inspect_plot)
    evidence_figures.plot_review_window_coverage(tmp_path / "unused.png", [
        {"duration_minutes": 30, "window_counts": {"complete": 6, "partial": 1, "unavailable": 1}},
        {"duration_minutes": 120, "window_counts": {"complete": 1, "unavailable": 1}},
    ])
