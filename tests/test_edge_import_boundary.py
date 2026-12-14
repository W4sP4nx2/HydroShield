import ast
from pathlib import Path


def test_edge_runtime_does_not_import_training_frameworks():
    app_root = Path(__file__).parents[1] / "backend" / "app"
    forbidden = {"torch", "torchvision", "transformers"}
    violations = []
    for path in app_root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = {node.module.split(".")[0]}
            else:
                continue
            if names & forbidden:
                violations.append(f"{path}: {sorted(names & forbidden)}")
    assert not violations, violations


def test_edge_runtime_has_one_release_bound_vision_path():
    app_root = Path(__file__).parents[1] / "backend" / "app"
    main_source = (app_root / "main.py").read_text(encoding="utf-8")
    compatibility_router = (app_root / "vision" / "routes.py").read_text(
        encoding="utf-8"
    )
    compatibility_segmenter = (app_root / "vision" / "segmenter.py").read_text(
        encoding="utf-8"
    )

    assert "def create_app(" in main_source
    assert "from app.vision.routes" not in main_source
    assert 'allow_origins=["*"]' not in main_source
    assert "@router." not in compatibility_router
    assert "/Users/" not in compatibility_router
    assert "WaterSegmenter" not in compatibility_segmenter
    assert "from .onnx_segmenter import OnnxSegmenter" in compatibility_segmenter
