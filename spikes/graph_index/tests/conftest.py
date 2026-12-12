from pathlib import Path

import pytest

from graph_index_spike.adapters.duckdb_store import DuckDBGraphStore
from graph_index_spike.application import index_repository

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def graph():
    return index_repository(FIXTURES)


@pytest.fixture()
def store(graph):
    s = DuckDBGraphStore(":memory:")
    s.save(graph)
    yield s
    s.close()
