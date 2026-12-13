from pathlib import Path

import pytest

from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

FIXTURES = Path(__file__).parents[2] / "fixtures"


@pytest.fixture(scope="session")
def graph() -> CodeMap:
    return index(FIXTURES / "sample_repo")
