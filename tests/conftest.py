import pytest

from niyukti.companies import NAMES, load


@pytest.fixture(scope="session")
def exams(tmp_path_factory):
    """Every company's exam split, built fresh."""
    root = tmp_path_factory.mktemp("exam")
    return {name: (root / name, *load(name).build("exam", root / name)) for name in NAMES}
