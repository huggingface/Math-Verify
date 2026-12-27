import pytest

from math_verify import ExprExtractionConfig, LatexExtractionConfig, parse, verify


@pytest.mark.parametrize(
    "gold,pred,expected",
    [
        (
            r"\[ 10^5 \]",
            r"Therefore the maximum number is $10^5$. $\blacksquare$",
            1,
        ),
        (
            r"\[ 2^{n+1} - 2(n+1) \]",
            r"Thus the count is $2^{n+1} - 2(n+1)$. $\blacksquare$",
            1,
        ),
        (
            r"$4$",
            r"Hence the largest guaranteed score is $4$. $\square$",
            1,
        ),
        (
            r"$y = -\frac{1}{4}$",
            r"So $y = -\frac{1}{4}$. $\Box$",
            1,
        ),
        (
            r"$4$",
            r"Hence the largest guaranteed score is $5$. $\blacksquare$",
            0,
        ),
    ],
)
def test_ignore_trailing_qed_symbols(gold, pred, expected):
    cfg = [LatexExtractionConfig(boxed_match_priority=0), ExprExtractionConfig()]
    assert int(verify(parse(gold, cfg), parse(pred, cfg))) == expected
