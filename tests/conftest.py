import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from gex.config import load_config  # noqa: E402


@pytest.fixture
def config(tmp_path):
    loaded = load_config(ROOT / "config.toml")
    loaded.cache_dir = tmp_path / "cache"
    loaded.chains_dir = tmp_path / "chains"
    loaded.manual_csv_dir = tmp_path / "manual"
    loaded.output_dir = tmp_path / "output"
    loaded.manual_csv_dir.mkdir()
    return loaded
