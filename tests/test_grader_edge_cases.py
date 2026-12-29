import pytest
from sympy import Interval, Rational, Union

from math_verify import parse, verify


@pytest.mark.parametrize(
    ("gold", "pred", "expected"),
    [
        # Equivalent scaled / shifted / negated / quadratic inequalities
        (r"$x < 5$", r"$2x < 10$", True),
        (r"$x > 5$", r"$-2x < -10$", True),
        (r"$x \le 2$", r"$3x + 1 \le 7$", True),
        (r"$x < 10$", r"$\frac{x}{2} < 5$", True),
        (r"$x^2 < 4$", r"$2x^2 < 8$", True),
        (r"$x^2 > 4$", r"$2x^2 > 8$", True),
        (r"$x < 0.333333$", r"$3x < 1$", True),
        # Non-equivalent inequalities must remain False
        (r"$x < 5$", r"$x < 6$", False),
        (r"$x < 5$", r"$x > 5$", False),
        (r"$x \le 5$", r"$x < 5$", False),
        (r"$x^2 < 4$", r"$x^2 < 9$", False),
        (r"$x < 5$", r"$y < 5$", False),
    ],
)
def test_inequality_solve_and_compare(gold: str, pred: str, expected: bool):
    assert verify(parse(gold), parse(pred)) is expected


def test_inequality_non_strict_variable_renaming():
    assert verify(parse(r"$x < 5$"), parse(r"$2y < 10$"), strict=False) is True
    assert verify(parse(r"$x < 5$"), parse(r"$2y < 10$"), strict=True) is False


@pytest.mark.parametrize(
    ("gold", "pred", "expected"),
    [
        (
            r"$\begin{pmatrix} \frac{1}{3} & \sin^2(x)+\cos^2(x) \end{pmatrix}$",
            r"$\begin{pmatrix} 0.333333 & 1 \end{pmatrix}$",
            True,
        ),
        (
            r"$\begin{pmatrix} \frac{1}{3} & (x+1)^2 \end{pmatrix}$",
            r"$\begin{pmatrix} 0.333333 & x^2+2x+1 \end{pmatrix}$",
            True,
        ),
        (
            r"$\begin{pmatrix} \frac{1}{3} & (\sqrt{2}+1)(\sqrt{2}-1) \end{pmatrix}$",
            r"$\begin{pmatrix} 0.333333 & 1 \end{pmatrix}$",
            True,
        ),
        (
            r"$\begin{pmatrix} \frac{1}{3} & \sin^2(x)+\cos^2(x) \end{pmatrix}$",
            r"$\begin{pmatrix} 0.333333 & 2 \end{pmatrix}$",
            False,
        ),
        (
            r"$\begin{pmatrix} \frac{1}{3} & 1 \end{pmatrix}$",
            r"$\begin{pmatrix} 0.333333 \\ 1 \end{pmatrix}$",
            False,
        ),
    ],
)
def test_matrix_mixed_float_and_symbolic(gold: str, pred: str, expected: bool):
    assert verify(parse(gold), parse(pred)) is expected


@pytest.mark.parametrize(
    ("gold", "pred", "expected"),
    [
        (
            r"$(0, \frac{1}{3}) \cup (\frac{2}{3}, 1)$",
            r"$(0, 0.333333) \cup (0.666667, 1)$",
            True,
        ),
        (
            r"$(0, \frac{1}{3}) \cup (\frac{2}{3}, 1)$",
            r"$(0.666667, 1) \cup (0, 0.333333)$",
            True,
        ),
        (
            r"$(0, \sin(\frac{\pi}{6})) \cup (1, 2)$",
            r"$(0, \frac{1}{2}) \cup (1, 2)$",
            True,
        ),
        (
            r"$(0, (x+1)^2) \cup (x, 2x)$",
            r"$(0, x^2+2x+1) \cup (x, 2x)$",
            True,
        ),
        (
            r"$(0, \frac{2x+2}{2}) \cup (x, 2x)$",
            r"$(0, x+1) \cup (x, 2x)$",
            True,
        ),
        # Mismatched length and non-equivalent unions must remain False
        (
            r"$(0, \frac{1}{3}) \cup (\frac{2}{3}, 1)$",
            r"$(0, 0.333333) \cup (0.666667, 1) \cup (2, 3)$",
            False,
        ),
        (
            r"$(0, \frac{1}{3}) \cup (\frac{2}{3}, 1)$",
            r"$(0, 0.333333) \cup (0.5, 1)$",
            False,
        ),
        (
            r"$[0, \frac{1}{3}] \cup (\frac{2}{3}, 1)$",
            r"$(0, 0.333333) \cup (0.666667, 1)$",
            False,
        ),
    ],
)
def test_union_set_recursive_comparison(gold: str, pred: str, expected: bool):
    assert verify(parse(gold), parse(pred)) is expected


def test_union_one_to_one_matching_rejects_duplicate_components():
    i1 = Interval.open(0, Rational(1, 3))
    i1_float = Interval.open(0, 0.333333)
    i2 = Interval.open(2, 3)

    dup_union = Union(i1, i1, evaluate=False)
    distinct_union = Union(i1_float, i2, evaluate=False)

    assert verify(dup_union, distinct_union) is False
    assert verify(distinct_union, dup_union) is False


@pytest.mark.parametrize(
    ("raw", "expected_val", "expected_str"),
    [
        ("0", 0, "0"),
        ("-0", 0, "0"),
        ("000", 0, "0"),
        ("-000", 0, "0"),
        ("007", 7, "7"),
        ("-07", -7, "-7"),
        ("-007", -7, "-7"),
    ],
)
def test_parse_negative_leading_zero_integers(
    raw: str, expected_val: int, expected_str: str
):
    parsed = parse(raw)
    assert parsed == [expected_val, expected_str]


def test_parse_negative_leading_zero_decimals_and_verify():
    parsed_dec = parse("-00.5")
    assert len(parsed_dec) == 2
    assert float(parsed_dec[0]) == -0.5
    assert parsed_dec[1] == "-0.5"

    assert verify(parse("-7"), parse("-007")) is True
    assert verify(parse("-7"), parse("-07")) is True
    assert verify(parse("0"), parse("-000")) is True
    assert verify(parse("-0.5"), parse("-00.5")) is True
