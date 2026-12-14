import json
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
NOTEBOOK = ROOT / "docs/notebooks/hydroshield_onnx_inference.ipynb"


@pytest.mark.parametrize("selected", ["usable", "overexposed"])
def test_onnx_notebook_holds_frame_metrics_on_source_quality_failure(
    selected, monkeypatch, capsys,
):
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    display = pytest.importorskip("IPython.display")
    plt = pytest.importorskip("matplotlib.pyplot")
    monkeypatch.chdir(ROOT)
    tables = []
    monkeypatch.setattr(display, "display", tables.append)
    monkeypatch.setattr(plt, "show", lambda: plt.close("all"))
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    namespace = {}
    for cell in cells:
        if cell["cell_type"] != "code":
            continue
        exec(compile("".join(cell["source"]), f"onnx-notebook-{cell['id']}", "exec"), namespace)
        if cell["id"] == "inputs":
            namespace["SYNTHETIC_FRAME"] = selected

    stats = dict(tables[0].itertuples(index=False, name=None))
    report = capsys.readouterr().out
    assert len(namespace["model_digest"]) == 64
    assert f"ONNX SHA-256 {namespace['model_digest']}" in report
    if selected == "usable":
        assert namespace["segmenter"].loaded
        assert stats["Frame status"] == "Analyzed"
        assert stats["Conformal status"] == "uncalibrated"
        assert 0 < stats["Water-presence score"] < 1
        assert len(tables) == 2
    else:
        assert not namespace["segmenter"].loaded
        assert stats["Frame status"] == "Held"
        assert stats["Water-presence score"] == "Unavailable"
        assert stats["Conformal status"] == "Unavailable"
        assert stats["Prediction set"] == "Unavailable"
        assert "white fraction" in report
        assert len(tables) == 1
