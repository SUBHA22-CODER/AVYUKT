import pytest

from check_dependencies import main


def answers(faulty=(), control=("X",)):
    return lambda packages: [list("F") if name in faulty else [] for name, _ in packages[:-1]] + [list(control)]


def broken(packages):
    raise OSError("offline")


@pytest.mark.parametrize("ask, code", [
    (answers(), 0), (answers({"pip"}), 0), (answers({"fastapi"}), 1),
    (answers(control=()), 2), (broken, 2),
])
def test_result_codes(ask, code):
    assert main(ask) == code
