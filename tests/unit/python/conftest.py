from pathlib import Path

import pytest

from code_reading_assistant.adapters.parsing.treesitter_python import TreeSitterParser
from code_reading_assistant.application.usecases.indexing import index_repository
from code_reading_assistant.domain.map import CodeMap

FIXTURES = Path(__file__).parents[2] / "fixtures"


@pytest.fixture(scope="session")
def graph() -> CodeMap:
    return index_repository(FIXTURES / "sample_repo", TreeSitterParser(), frameworks=[])
