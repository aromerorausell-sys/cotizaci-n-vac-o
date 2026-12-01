import pytest

from core.catalog import Catalog
from core.config import ROOT
from core.engine import QuoteEngine

DEMO = ROOT / "data" / "demo"


@pytest.fixture(scope="session")
def catalog():
    return Catalog(DEMO)


@pytest.fixture(scope="session")
def engine(catalog):
    return QuoteEngine(catalog)
