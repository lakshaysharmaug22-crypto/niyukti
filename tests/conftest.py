import pytest

from niyukti.companies import NAMES, load
from niyukti.companies.devdar import build_crossing
from niyukti.search import Index, database


@pytest.fixture(scope="session")
def exams(tmp_path_factory):
    """Every company's exam split, built fresh."""
    root = tmp_path_factory.mktemp("exam")
    return {name: (root / name, *load(name).build("exam", root / name)) for name in NAMES}


@pytest.fixture(scope="session")
def crossing(tmp_path_factory):
    """The forty cases that cross the day the policy changed."""
    folder = tmp_path_factory.mktemp("crossing")
    return folder, *build_crossing(folder)


@pytest.fixture(scope="session")
def postgres():
    """A private Postgres for the test run, or the one in DATABASE_URL."""
    with database() as url:
        yield url


@pytest.fixture
def index(postgres):
    made = Index(postgres)
    yield made
    made.close()
