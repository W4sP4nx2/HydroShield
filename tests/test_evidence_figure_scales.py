from collections import Counter
from datetime import datetime, timedelta
from types import SimpleNamespace

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.text import Text
import pytest

from hydroshield.evaluation import evidence_figures as figures
from hydroshield.evaluation.turbidity_replay import SensorReplay


@pytest.fixture
def capture(monkeypatch):
    result = SimpleNamespace(fig=None)
    save = figures._save

    def keep(fig, path, caption, source):
        result.fig = fig
        save(fig, path, caption, source)

    monkeypatch.setattr(figures, "_save", keep)
    return result


@pytest.mark.parametrize(
    ("values", "threshold"),
    [([1.0, None, 16.4], 12.25), ([1.0, None, 16.4], 22.0), ([1.0, None, 22.0], 22.0)],
)
def test_signal_starts_at_zero_and_contains_peaks_and_threshold(tmp_path, capture, values, threshold):
    stamps = [datetime(2024, 1, 29) + timedelta(minutes=offset) for offset in (0, 10, 30)]
    sensor = SensorReplay(
        stamps, [("usable" if value is not None else "missing_timestamp", value) for value in values],
        2, Counter(), [],
    )
    figures.plot_colmslie(tmp_path / "signal.png", sensor, threshold)
    axis = capture.fig.axes[0]
    assert axis.get_ylim()[0] == 0
    assert axis.get_ylim()[1] > max(threshold, *(value for value in values if value is not None))
    ticks = axis.get_yticks()
    assert ticks[0] == 0
    for left, right in zip(ticks, ticks[1:]):
        assert right - left == pytest.approx(ticks[1] - ticks[0])
    timestamps = axis.lines[0].get_xdata(orig=False)
    assert timestamps[2] - timestamps[1] == pytest.approx(2 * (timestamps[1] - timestamps[0]))
    assert axis.lines[0].get_ydata()[2] == values[2]
    assert all(value == threshold for value in axis.lines[1].get_ydata())
    # Use the label-only extents so the chart's own leader cannot look like a collision.
    canvas = FigureCanvasAgg(capture.fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    label_boxes = [Text.get_window_extent(annotation, renderer) for annotation in axis.texts]
    assert len(label_boxes) == 2
    assert not label_boxes[0].overlaps(label_boxes[1])


def test_normalized_windows_use_source_counts_and_keep_narrow_labels_visible(tmp_path, capture):
    cadences = [
        {"duration_minutes": 30, "window_counts": {"complete": 334, "partial": 1, "unavailable": 1}},
        {"duration_minutes": 120, "window_counts": {"complete": 52, "partial": 19, "unavailable": 13}},
    ]
    figures.plot_review_window_coverage(tmp_path / "windows.png", cadences)
    axis = capture.fig.axes[0]
    assert axis.get_xlim() == (0, 1)
    assert [tick.get_text() for tick in axis.get_xticklabels()] == ["0%", "25%", "50%", "75%", "100%"]
    assert [tick.get_text() for tick in axis.get_yticklabels()] == ["30 min\n336 windows", "120 min\n84 windows"]
    widths = [patch.get_width() for patch in axis.patches]
    assert widths == pytest.approx([334/336, 1/336, 1/336, 52/84, 19/84, 13/84])
    assert axis.patches[-1].get_x() + axis.patches[-1].get_width() == pytest.approx(1)
    assert "1 unavailable · 0.3%" in {label.get_text() for label in axis.texts}
    canvas = FigureCanvasAgg(capture.fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    boxes = [Text.get_window_extent(annotation, renderer) for annotation in axis.texts]
    assert all(not box.overlaps(other) for index, box in enumerate(boxes) for other in boxes[:index])
