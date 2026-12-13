import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import sympy as sp

from math_verify import parse, verify
from math_verify.modular_eq import modular_symbolic_eq


@pytest.mark.parametrize(
    "gold,pred,expected",
    [
        # High-degree hyperbolic / exponential identities that timeout in sympy.simplify
        (r"$\tanh(60 x)$", r"$\frac{e^{120 x} - 1}{e^{120 x} + 1}$", True),
        (r"$\cosh^2(80 x) - \sinh^2(80 x)$", r"$1$", True),
        (
            r"$\frac{\cosh(40 x)}{\sinh(40 x)}$",
            r"$\frac{e^{80 x} + 1}{e^{80 x} - 1}$",
            True,
        ),
        (r"$\frac{1}{\cosh^2(50 x)} + \tanh^2(50 x)$", r"$1$", True),
        (
            r"$e^{\frac{e^{80 x} - 1}{e^{x} - 1} - \frac{e^{80 x} - e^{x}}{e^{x} - 1}}$",
            r"$e$",
            True,
        ),
        (r"$(e^x + e^{-x})^{150}$", r"$e^{150 x} + e^{-150 x}$", False),
        # High-degree polynomial and rational rollouts
        (r"$(x + y + 1)^{120}$", r"$x^{120} + y^{120} + 1$", False),
        (r"$\frac{x^{120} - 1}{x^{60} - 1}$", r"$x^{60} + 1$", True),
        (r"$\frac{x^{120} - 1}{x^{60} - 1}$", r"$x^{60} - 1$", False),
        # Rational exponential bases & nested towers
        (r"$2^{3 x + 1}$", r"$2 \cdot 8^x$", True),
        (r"$4^{2^{x - 1}}$", r"$2^{2^x}$", True),
        (r"$4^{2^x}$", r"$2^{2^{x + 1}}$", True),
        (r"$4^{2^x}$", r"$2^{2^x + 1}$", False),
        (r"$2^{\frac{x^2 + x}{x}}$", r"$2 \cdot 2^x$", True),
        # Exact logarithms & mixed log-exp constants
        (r"$\ln(2^{500} \cdot 3^{400})$", r"$500\ln(2) + 400\ln(3)$", True),
        (r"$\ln(2^{500} \cdot 3^{400})$", r"$500\ln(2) + 401\ln(3)$", False),
        (r"$e^{2\ln(3) + x}$", r"$9 e^x$", True),
        (r"$e^{\ln(12)}$", r"$12$", True),
        (r"$2^{\ln(3)}$", r"$3^{\ln(2)}$", True),
        (r"$\sinh(\ln(3))$", r"$\frac{4}{3}$", True),
        (r"$\tanh(\ln(2) + x)$", r"$\frac{4 e^{2x} - 1}{4 e^{2x} + 1}$", True),
        (r"$\log_2(8) + \frac{\ln(81)}{\ln(3)}$", r"$7$", True),
        # Trigonometric identities & compositions
        (r"$\tan(60 x)$", r"$\frac{2\tan(30 x)}{1 - \tan^2(30 x)}$", True),
        (r"$\sin(80 x)$", r"$2\sin(40 x)\cos(40 x)$", True),
        (r"$\sec^2(70 x) - \tan^2(70 x)$", r"$1$", True),
        (r"$e^{\sin(30 x)}$", r"$e^{2\sin(15 x)\cos(15 x)}$", True),
    ],
)
def test_modular_fast_path_identities(gold: str, pred: str, expected: bool):
    g_parsed = parse(gold)
    p_parsed = parse(pred)
    t0 = time.perf_counter()
    result = verify(g_parsed, p_parsed, timeout_seconds=2)
    elapsed = time.perf_counter() - t0
    assert result is expected
    assert elapsed < 0.5


def test_direct_sympy_hyperbolic_functions():
    x = sp.Symbol("x", real=True)
    assert verify(sp.coth(40 * x), (sp.exp(80 * x) + 1) / (sp.exp(80 * x) - 1))
    assert verify(sp.sech(50 * x) ** 2 + sp.tanh(50 * x) ** 2, sp.Integer(1))
    assert verify(sp.coth(40 * x) ** 2 - sp.csch(40 * x) ** 2, sp.Integer(1))


@pytest.mark.parametrize(
    "gold,pred,expected",
    [
        # Branch-cut and domain-sensitive cases must fall back to SymPy semantics
        (r"$\ln(x^2)$", r"$2\ln(x)$", False),
        (r"$\ln(x) + \ln(y)$", r"$\ln(xy)$", False),
        (r"$\ln(2x)$", r"$\ln(2) + \ln(x)$", True),
        (r"$\sqrt{x^2}$", r"$x$", False),
        (r"$\sqrt{x^2}$", r"$|x|$", True),
        (r"$\sqrt{2} \cdot \sqrt{2}$", r"$2$", True),
        (r"$2^{\frac{x + 1}{2}}$", r"$\sqrt{2} \cdot 2^{\frac{x}{2}}$", True),
        (r"$\sin(x + \pi)$", r"$-\sin(x)$", True),
    ],
)
def test_modular_fallback_preserves_sympy_semantics(
    gold: str, pred: str, expected: bool
):
    g_parsed = parse(gold)
    p_parsed = parse(pred)
    assert modular_symbolic_eq(g_parsed[0], p_parsed[0]) is None
    assert verify(g_parsed, p_parsed) is expected


def test_unevaluated_exp_of_symbolic_logs_falls_back():
    x = sp.Symbol("x", real=True)
    y = sp.Symbol("y", real=True)
    lhs = sp.exp(
        sp.Add(
            sp.log(x, evaluate=False),
            sp.log(y, evaluate=False),
            evaluate=False,
        ),
        evaluate=False,
    )
    assert modular_symbolic_eq(lhs, x * y) is None
    assert verify(lhs, x * y) is True


def test_multithreaded_verify_without_signal_timeout():
    pairs = [
        (
            parse(r"$\tanh(60 x)$"),
            parse(r"$\frac{e^{120 x} - 1}{e^{120 x} + 1}$"),
            True,
        ),
        (parse(r"$(x + y + 1)^{120}$"), parse(r"$x^{120} + y^{120} + 1$"), False),
        (
            parse(r"$(e^x + e^{-x})^{150}$"),
            parse(r"$e^{150 x} + e^{-150 x}$"),
            False,
        ),
        (parse(r"$2^{3 x + 1}$"), parse(r"$2 \cdot 8^x$"), True),
    ] * 8

    def worker(item):
        g, p, exp = item
        return verify(g, p, timeout_seconds=None) is exp

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, pairs))

    assert all(results)
