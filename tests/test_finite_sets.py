from sympy import FiniteSet, Float, Rational, Tuple, symbols

from math_verify import parse, verify


def test_equivalent_set_with_different_sort_order():
    factored = parse(r"$\{(x+1)^2, x+2\}$", parsing_timeout=None)
    expanded = parse(r"$\{x^2+2x+1, x+2\}$", parsing_timeout=None)
    assert verify(factored, expanded, timeout_seconds=None)
    assert verify(expanded, factored, timeout_seconds=None)


def test_set_can_reassign_an_approximate_match():
    # The two floats each match either rational to six places. The rational
    # numbers themselves are distinct, so pairing the two floats first fails.
    gold = FiniteSet(Float("0.33333295"), Rational(1, 3))
    pred = FiniteSet(Float("0.3333331"), Rational(3333334, 10000000))
    assert verify(gold, pred, timeout_seconds=None)
    assert not verify(gold, pred, float_rounding=8, timeout_seconds=None)


def test_distinct_set_entries_cannot_reuse_the_same_match():
    x = symbols("x")
    gold = FiniteSet((x + 1) ** 2, x**2 + 2 * x + 1)
    pred = FiniteSet((x + 1) ** 2, x + 2)
    assert not verify(gold, pred, timeout_seconds=None)


def test_tuple_comparison_still_respects_order():
    x = symbols("x")
    gold = Tuple((x + 1) ** 2, x + 2)
    pred = Tuple(x + 2, x**2 + 2 * x + 1)
    assert not verify(gold, pred, timeout_seconds=None)
