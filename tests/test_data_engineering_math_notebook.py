import json
from pathlib import Path


NOTEBOOK = (
    Path(__file__).parents[1]
    / "docs"
    / "notebooks"
    / "hydroshield_data_engineering_math.ipynb"
)


def test_data_engineering_math_notebook_is_thin_and_unexecuted() -> None:
    payload = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    code_cells = [cell for cell in payload["cells"] if cell["cell_type"] == "code"]
    source = "\n".join("".join(cell["source"]) for cell in code_cells)
    assert "hydroshield.evaluation.data_quality" in source
    assert "acknowledgement_time_summary" in source
    assert "false_reviews_per_station_day" in source
    assert "build_pretraining_equation_receipt" in source
    assert "validate_pretraining_equation_receipt" in source
    assert "precipitation_accumulation" in source
    assert "water_fraction" in source
    assert "binary_slice_metrics" in source
    assert "finite_metric_gap" in source
    assert "equation_blockers == ()" in source
    assert all(cell["execution_count"] is None for cell in code_cells)
    assert all(cell["outputs"] == [] for cell in code_cells)


def test_data_engineering_math_notebook_executes_top_to_bottom() -> None:
    payload = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    namespace: dict[str, object] = {"__name__": "__notebook_test__"}
    for index, cell in enumerate(payload["cells"]):
        if cell["cell_type"] == "code":
            source = "".join(cell["source"])
            exec(compile(source, f"math-notebook-cell-{index}", "exec"), namespace)
