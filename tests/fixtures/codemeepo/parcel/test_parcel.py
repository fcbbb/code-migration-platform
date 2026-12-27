from quote import quote
from rates import postage


def test_boundaries():
    assert postage(0) == 0
    assert quote(500) == "2.50"
    assert quote(501) == "3.25"


def test_invalid():
    try:
        quote(-1)
    except ValueError as exc:
        assert str(exc) == "negative weight"
    else:
        raise AssertionError("expected ValueError")


if __name__ == "__main__":
    test_boundaries()
    test_invalid()
