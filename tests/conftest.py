import pytest

import copy

from helpers import CASE, COMPILER, ENGINES, MODEL, TARGETS


@pytest.fixture
def model():
    return copy.deepcopy(MODEL)


@pytest.fixture
def contracts():
    return {name: copy.deepcopy(CASE[name].contract) for name in "ABC"}


@pytest.fixture(params=TARGETS, ids=[dialect for _, dialect in TARGETS])
def db(request):
    """A database loaded with the brief's fixtures, plus the dialect to compile for."""
    engine, dialect = request.param
    conn = ENGINES[engine]()
    conn.dialect = dialect
    conn.compile = lambda model, contract: COMPILER.compile(model, contract, dialect).sql
    yield conn
    conn.close()
