import pytest

from plantpilot.data import load_subset
from plantpilot.rag import KnowledgeBase


@pytest.fixture(scope="session")
def cmapss():
    return load_subset()


@pytest.fixture(scope="session")
def kb(tmp_path_factory):
    # build in a temp dir so tests never touch the committed artifacts
    return KnowledgeBase.build(out_dir=tmp_path_factory.mktemp("rag"))
