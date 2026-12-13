import pytest
from sympy import MatrixSymbol, symbols

from math_verify import verify
from tests.test_all import compare_strings


@pytest.mark.parametrize(
    "gold, pred, strict, expected",
    [(r"$f(x)$", r"$f(y)$", True, 0), (r"$f(x)$", r"$f(y)$", False, 1)],
)
def test_strict_variable_comparison(gold, pred, strict, expected):
    assert (
        compare_strings(gold, pred, match_types=["latex", "expr"], strict=strict)
        == expected
    )


def test_non_strict_matches_variables_in_sort_order():
    a, b, x, y = symbols("a b x y")
    assert verify(a + 2 * b, x + 2 * y, strict=False, timeout_seconds=None)
    assert not verify(a + 2 * b, 2 * x + y, strict=False, timeout_seconds=None)
    assert not verify(a + 2 * b, x + 2 * y, strict=True, timeout_seconds=None)


def test_non_strict_renames_overlapping_variables_simultaneously():
    x, y, z = symbols("x y z")
    # Renaming x to y must not cause the new y to be renamed to z as well.
    assert verify(y + 2 * z, x + 2 * y, strict=False, timeout_seconds=None)
    assert verify(x + 2 * y, y + 2 * z, strict=False, timeout_seconds=None)


def test_non_strict_matrix_symbols_keep_their_shape():
    x, y, z = (MatrixSymbol(name, 2, 2) for name in "XYZ")
    assert verify(y + 2 * z, x + 2 * y, strict=False, timeout_seconds=None)
