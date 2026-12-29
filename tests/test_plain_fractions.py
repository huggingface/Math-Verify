import pytest

from math_verify import parse, verify


@pytest.mark.parametrize("command", ["frac", "dfrac", "tfrac"])
@pytest.mark.parametrize(
    "expression, expected",
    [
        (r"\CMD{84}{2}", "42"),
        (r"-\CMD{3}{2}", "-1.5"),
        (r"The final answer is \CMD {9} {3}.", "3"),
        (r"\CMD{10}{2}%", "0.05"),
    ],
)
def test_plain_fraction_commands(command, expression, expected):
    result = parse(expression.replace("CMD", command), parsing_timeout=0)
    assert verify(parse(expected, parsing_timeout=0), result, timeout_seconds=0)
    assert not verify(parse("43", parsing_timeout=0), result, timeout_seconds=0)
