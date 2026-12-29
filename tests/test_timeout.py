import os
import signal
import threading
import time
from unittest.mock import patch

import pytest

from math_verify.errors import TimeoutException
from math_verify.grader import verify
from math_verify.parser import parse
from math_verify.utils import timeout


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


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGALRM test")
def test_timeout_preserves_outer_sigalrm():
    fired: list[float] = []

    def outer_handler(signum, frame):
        fired.append(time.monotonic())

    prev_handler = signal.signal(signal.SIGALRM, outer_handler)
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.4)
        parsed = parse("$1 + 1$")
        assert parsed[0].doit() == 2
        assert verify(parsed, parse("$2$")) is True

        remaining, _ = signal.getitimer(signal.ITIMER_REAL)
        assert remaining > 0
        assert signal.getsignal(signal.SIGALRM) is outer_handler

        deadline = time.monotonic() + 1.0
        while not fired and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(fired) == 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prev_handler)


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGALRM test")
def test_timeout_nested_inner_shorter_preserves_outer():
    outer_remaining_after_inner = None

    @timeout(2)
    def outer():
        nonlocal outer_remaining_after_inner

        @timeout(1)
        def inner():
            time.sleep(3)

        with pytest.raises(TimeoutException):
            inner()

        outer_remaining_after_inner = signal.getitimer(signal.ITIMER_REAL)[0]
        return "outer_ok"

    assert outer() == "outer_ok"
    assert outer_remaining_after_inner is not None
    assert 0.2 < outer_remaining_after_inner < 1.5


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGALRM test")
def test_timeout_nested_outer_shorter_triggers_outer_deadline():
    class OuterDeadlineError(Exception):
        pass

    def outer_handler(signum, frame):
        raise OuterDeadlineError("outer expired")

    prev_handler = signal.signal(signal.SIGALRM, outer_handler)
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.25)

        @timeout(5)
        def slow_inner():
            time.sleep(2)

        start = time.monotonic()
        with pytest.raises(OuterDeadlineError):
            slow_inner()
        elapsed = time.monotonic() - start
        assert elapsed < 1.0
        assert signal.getsignal(signal.SIGALRM) is outer_handler
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prev_handler)


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGALRM test")
def test_timeout_restores_handler_when_timer_setup_fails():
    orig_handler = signal.getsignal(signal.SIGALRM)
    try:
        with patch("signal.setitimer", side_effect=OSError("timer failure")):

            @timeout(1)
            def noop():
                return 42

            with pytest.raises(OSError, match="timer failure"):
                noop()

        assert signal.getsignal(signal.SIGALRM) is orig_handler
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, orig_handler)


def test_timeout_disabled_for_none_or_non_positive():
    @timeout(None)
    def fn_none():
        return 1

    @timeout(0)
    def fn_zero():
        return 2

    @timeout(-1)
    def fn_neg():
        return 3

    assert fn_none() == 1
    assert fn_zero() == 2
    assert fn_neg() == 3


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGALRM test")
def test_timeout_non_main_thread_raises_value_error_cleanly():
    orig_handler = signal.getsignal(signal.SIGALRM)
    errors: list[Exception] = []

    def worker():
        try:
            parse("$1 + 1$", parsing_timeout=1)
        except Exception as exc:
            errors.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join()

    assert len(errors) == 1
    assert isinstance(errors[0], ValueError)
    assert "threaded environment" in str(errors[0])
    assert signal.getsignal(signal.SIGALRM) is orig_handler
