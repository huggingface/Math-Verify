import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from unittest.mock import patch

import pytest

from math_verify.grader import verify
from math_verify.parser import parse


@patch("math_verify.parser.parse_expr")
def test_timeout_expr(mock_parse_expr):
    # Mock the parsing function to simulate a delay
    def delayed_parse(*args, **kwargs):
        time.sleep(5)  # Simulate a delay longer than the timeout
        return "parsed_expr"

    mock_parse_expr.side_effect = delayed_parse

    # Test that the timeout is triggered
    x = parse(
        "1+1",
        parsing_timeout=1,
        extraction_mode="first_match",
        fallback_mode="no_fallback",
    )
    assert x == []


@patch("math_verify.parser.latex2sympy")
def test_timeout_latex(mock_parse_latex):
    # Mock the parsing function to simulate a delay
    def delayed_parse(*args, **kwargs):
        time.sleep(5)  # Simulate a delay longer than the timeout
        return "parsed_expr"

    mock_parse_latex.side_effect = delayed_parse

    # Test that the timeout is triggered
    x = parse(
        "$1+1$",
        parsing_timeout=1,
        extraction_mode="first_match",
        fallback_mode="no_fallback",
    )
    assert x == []


@patch("math_verify.grader.sympy_expr_eq")
def test_timeout_verify(mock_verify):
    # Mock the verify function to simulate a delay
    def delayed_sympy_expr_eq(*args, **kwargs):
        time.sleep(5)  # Simulate a delay longer than the timeout
        return True

    mock_verify.side_effect = delayed_sympy_expr_eq

    gold = [parse("1+1")[0]]
    assert not verify(gold, gold, timeout_seconds=1)


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal-based timeout")
def test_threaded_parse_names_correct_timeout_parameter():
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(ValueError, match="parsing_timeout=None"):
            pool.submit(parse, "1/2", parsing_timeout=1).result()
        assert pool.submit(parse, "1/2", parsing_timeout=None).result()


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal-based timeout")
def test_threaded_verify_names_correct_timeout_parameter():
    gold = parse("1/2")
    pred = parse("0.5")
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(ValueError, match="timeout_seconds=None"):
            pool.submit(verify, gold, pred, timeout_seconds=1).result()
        assert pool.submit(verify, gold, pred, timeout_seconds=None).result()


def _grade_in_process():
    correct = verify(
        parse("1/2", parsing_timeout=1),
        parse("0.5", parsing_timeout=1),
        timeout_seconds=1,
    )
    with patch("math_verify.parser.parse_expr") as mock_parse:

        def delayed_parse(*args, **kwargs):
            time.sleep(2)
            return "too late"

        mock_parse.side_effect = delayed_parse
        timed_out = parse(
            "1+1",
            parsing_timeout=1,
            extraction_mode="first_match",
            fallback_mode="no_fallback",
        )
    return correct, timed_out


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal-based timeout")
def test_process_worker_preserves_timeout():
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        assert pool.submit(_grade_in_process).result(timeout=20) == (True, [])
