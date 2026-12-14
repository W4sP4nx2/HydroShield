from pathlib import Path
import re

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


BACKEND = Path(__file__).resolve().parents[1] / "backend"


def test_edge_lock_hashes_every_package_and_covers_runtime_constraints():
    contents = (BACKEND / "requirements-edge.lock.txt").read_text()
    declarations = [
        line.strip()
        for line in contents.replace("\\\n", " ").splitlines()
        if line and line[0].isalpha()
    ]
    pins = {}
    for declaration in declarations:
        requirement, _, hashes = declaration.partition(" --hash=sha256:")
        assert re.search(r"\b[a-f0-9]{64}\b", hashes), declaration
        locked = Requirement(requirement.strip())
        (version,) = locked.specifier
        assert version.operator == "==" and "*" not in version.version
        pins[canonicalize_name(locked.name)] = version.version

    for line in (BACKEND / "requirements-edge.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        requested = Requirement(line)
        assert pins[canonicalize_name(requested.name)] in requested.specifier
    assert {"torch", "tensorflow", "transformers"}.isdisjoint(pins)


def test_edge_image_uses_hashed_install_and_digest_pinned_base():
    dockerfile = (BACKEND / "Dockerfile").read_text()
    assert re.search(r"^FROM .+@sha256:[a-f0-9]{64} AS runtime$", dockerfile, re.M)
    assert (
        "--require-hashes" in dockerfile and "requirements-edge.lock.txt" in dockerfile
    )
    assert "pip check" in dockerfile
