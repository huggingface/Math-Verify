import sympy
from latex2sympy2_extended import NormalizationConfig

from math_verify import ExprExtractionConfig, LatexExtractionConfig, parse, verify


def test_gsm8k_final_number_takes_precedence_over_working():
    working = "Multiply the answer by 100 = 20%."
    assert not verify(parse("20"), parse(working + "\n#### 21"))
    assert verify(parse("4"), parse("Divide the answer of 28 days by 7.\n#### 4"))


def test_gsm8k_marker_is_an_explicit_anchor():
    config = [ExprExtractionConfig(try_extract_without_anchor=False)]
    assert parse("Earlier: 2\n#### -1,234.5  \n", config)[0] == sympy.Float("-1234.5")
    assert parse("#### 3\nMore work follows.", config) == []
    assert parse("#### 3/4", config) == []
    assert parse("Inline #### 3", config) == []


def test_boxed_match_priority():
    x = parse(
        "\\boxed{1}",
        (LatexExtractionConfig(),),
        fallback_mode="no_fallback",
        extraction_mode="first_match",
    )
    assert len(x) == 1

    # No extraction
    x = parse(
        "\\boxed{1}",
        (LatexExtractionConfig(boxed_match_priority=-1),),
        fallback_mode="no_fallback",
        extraction_mode="first_match",
    )
    assert len(x) == 0

    # final answer is match first
    x = parse(
        "final answer is $9999$, \\boxed{1}",
        (LatexExtractionConfig(boxed_match_priority=100),),
        fallback_mode="no_fallback",
        extraction_mode="first_match",
    )
    assert x[0] == sympy.Integer(9999)

    # An explicitly preferred box still wins over a trailing GSM8K answer.
    config = [LatexExtractionConfig(boxed_match_priority=0), ExprExtractionConfig()]
    assert parse("\\boxed{2}\n#### 3", config)[0] == sympy.Integer(2)


def test_normalization_config():
    x = parse(
        "$\\frac12$",
        (
            LatexExtractionConfig(
                normalization_config=NormalizationConfig(
                    basic_latex=True,
                    units=True,
                    malformed_operators=False,
                    nits=True,
                    boxed=True,
                    equations=True,
                )
            ),
        ),
        fallback_mode="no_fallback",
        extraction_mode="first_match",
    )
    assert len(x) == 0

    x = parse(
        "$\\frac12$",
        (
            LatexExtractionConfig(
                normalization_config=NormalizationConfig(
                    basic_latex=True,
                    units=True,
                    malformed_operators=True,
                    nits=True,
                    boxed=True,
                    equations=True,
                )
            ),
        ),
        fallback_mode="no_fallback",
        extraction_mode="first_match",
    )
    assert x[0] == sympy.Rational(1, 2)
