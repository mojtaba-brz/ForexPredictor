import os
from pathlib import Path

import pytest

from indicator_lab.fixtures import create_synthetic_bundle

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    return create_synthetic_bundle(tmp_path / "synthetic")
