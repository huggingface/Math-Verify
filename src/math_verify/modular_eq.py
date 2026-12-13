# MIT License
#
# Copyright (c) 2024 The HuggingFace Team
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Thread-safe modular identity testing for algebraic, exponential, logarithmic,
hyperbolic, and trigonometric SymPy expressions.

Evaluates expressions over precomputed prime chains p_0 | (p_1 - 1) | ... | (p_4 - 1)
with p_l = 1 (mod 4), lifting additive exponent identities into multiplicative
homomorphisms u -> g_l^(u mod p_{l-1}) mod p_l while decomposing positive rational
logarithms and exponential bases via Bernstein's factorization-free coprime basis.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from fractions import Fraction

from sympy import (
    Add,
    Basic,
    E,
    Float,
    Integer,
    MatrixBase,
    MatrixExpr,
    Mul,
    Pow,
    Rational,
    Set,
    Symbol,
    Tuple,
    UnevaluatedExpr,
    cos,
    cosh,
    cot,
    coth,
    csc,
    csch,
    exp,
    log,
    nan,
    oo,
    pi,
    sec,
    sech,
    sin,
    sinh,
    tan,
    tanh,
    zoo,
)
from sympy.core.numbers import ImaginaryUnit
from sympy.core.relational import Relational

MAX_AST_NODES = 4096
MAX_LITERAL_BITS = 2048
MAX_LOG_BASIS_BITS = 2048
MAX_EXP_DEPTH = 4

# Three independent 5-level prime chains p_0 | (p_1 - 1) | ... | (p_4 - 1)
# with p_l > 2^58, p_l == 1 (mod 4), ord_{p_l}(g_l) == p_{l-1}, and i_l^2 == -1 (mod p_l).
_PRIME_CHAINS: tuple[tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]], ...] = (
    (
        (
            288230376151712789,
            5764607523034255781,
            1452681095804632456813,
            209186077795867073781073,
            15898141912485897607361549,
        ),
        (
            0,
            1048576,
            510964553994549227234,
            205179770615625390478537,
            75557863725914323419136,
        ),
        (
            166186150009108497,
            1851496362164626728,
            86971625189646973421,
            189599655054683818521911,
            11631733361387395206655197,
        ),
    ),
    (
        (
            288230376156711953,
            20752587083283260617,
            332041393332532169873,
            23906980319942316230857,
            1816930504315616033545133,
        ),
        (
            0,
            11529214964345053637,
            65536,
            4722366482869645213696,
            75557863725914323419136,
        ),
        (
            153863782497784359,
            19412609859168206918,
            125736949036408285282,
            2664893159205170533730,
            1207150911371170707245031,
        ),
    ),
    (
        (
            288230376170711797,
            93386641879310622229,
            3735465675172424889161,
            1972325876491040341477009,
            47335821035784968195448217,
        ),
        (
            0,
            58401523774111928136,
            1099511627776,
            39143851443782627413230,
            16777216,
        ),
        (
            100930388454298247,
            48150486137303617797,
            2660214908450437635603,
            858991393305621591335369,
            37851625562120200265993786,
        ),
    ),
)


class _UnsupportedExprError(Exception):
    """Raised when an expression lies outside the certified modular fragment."""


class _ModularSingularError(Exception):
    """Raised when a denominator vanishes at a sampled modular point."""


def _ppio(a: int, b: int) -> tuple[int, int]:
    """Split a = c * d where rad(c) | rad(b) and gcd(d, b) == 1."""
    if a <= 1 or b <= 1:
        return 1, a
    g = math.gcd(a, b)
    if g == 1:
        return 1, a
    c = g
    d = a // g
    while True:
        g = math.gcd(d, c)
        if g == 1:
            break
        c *= g
        d //= g
    return c, d


def _insert_coprime_atom(atoms: list[int], n: int) -> list[int]:
    if n <= 1:
        return atoms
    next_atoms: list[int] = []
    rem = n
    for b in atoms:
        if rem == 1:
            next_atoms.append(b)
            continue
        g = math.gcd(b, rem)
        if g == 1:
            next_atoms.append(b)
            continue
        c_b, d_b = _ppio(b, g)
        if d_b > 1:
            next_atoms.append(d_b)
        c_r, rem = _ppio(rem, g)
        next_atoms = _insert_coprime_atom(next_atoms, g)
        if c_b // g > 1:
            next_atoms = _insert_coprime_atom(next_atoms, c_b // g)
        if c_r // g > 1:
            next_atoms = _insert_coprime_atom(next_atoms, c_r // g)
    if rem > 1:
        next_atoms.append(rem)
    return next_atoms


def _exact_multiplicity(mut_n: int, base: int) -> tuple[int, int]:
    k = 0
    while mut_n % base == 0:
        mut_n //= base
        k += 1
    return k, mut_n


def _coprime_log_basis(
    rationals: list[Fraction],
) -> tuple[list[int], dict[Fraction, tuple[tuple[int, int], ...]]]:
    """Decompose positive rationals into a pairwise-coprime integer basis without factoring."""
    atoms: list[int] = []
    for r in rationals:
        if (
            r.numerator.bit_length() > MAX_LOG_BASIS_BITS
            or r.denominator.bit_length() > MAX_LOG_BASIS_BITS
        ):
            raise _UnsupportedExprError
        if r.numerator > 1:
            atoms = _insert_coprime_atom(atoms, r.numerator)
        if r.denominator > 1:
            atoms = _insert_coprime_atom(atoms, r.denominator)

    atoms.sort()
    decomp: dict[Fraction, tuple[tuple[int, int], ...]] = {}
    for r in rationals:
        num = r.numerator
        den = r.denominator
        entries: list[tuple[int, int]] = []
        for idx, b in enumerate(atoms):
            e_num, num = _exact_multiplicity(num, b) if num > 1 else (0, 1)
            e_den, den = _exact_multiplicity(den, b) if den > 1 else (0, 1)
            diff = e_num - e_den
            if diff != 0:
                entries.append((idx, diff))
        if num != 1 or den != 1:
            raise _UnsupportedExprError
        decomp[r] = tuple(entries)
    return atoms, decomp


@dataclass(frozen=True, slots=True)
class _IRNode:
    depth: int
    has_pi: bool
    has_log: bool


@dataclass(frozen=True, slots=True)
class _IRConst(_IRNode):
    p: int
    q: int


@dataclass(frozen=True, slots=True)
class _IRVar(_IRNode):
    key: str


@dataclass(frozen=True, slots=True)
class _IRImag(_IRNode):
    pass


@dataclass(frozen=True, slots=True)
class _IRLogRat(_IRNode):
    value: Fraction


@dataclass(frozen=True, slots=True)
class _IRLogAtom(_IRNode):
    atom_idx: int


@dataclass(frozen=True, slots=True)
class _IRAdd(_IRNode):
    args: tuple[_IRNode, ...]


@dataclass(frozen=True, slots=True)
class _IRMul(_IRNode):
    args: tuple[_IRNode, ...]


@dataclass(frozen=True, slots=True)
class _IRPowInt(_IRNode):
    base: _IRNode
    exponent: int


@dataclass(frozen=True, slots=True)
class _IRExp(_IRNode):
    arg: _IRNode


@dataclass(frozen=True, slots=True)
class _IRTrigExp(_IRNode):
    arg: _IRNode


_ZERO = _IRConst(depth=0, has_pi=False, has_log=False, p=0, q=1)
_ONE = _IRConst(depth=0, has_pi=False, has_log=False, p=1, q=1)
_MINUS_ONE = _IRConst(depth=0, has_pi=False, has_log=False, p=-1, q=1)
_HALF = _IRConst(depth=0, has_pi=False, has_log=False, p=1, q=2)
_TWO = _IRConst(depth=0, has_pi=False, has_log=False, p=2, q=1)
_IMAG = _IRImag(depth=0, has_pi=False, has_log=False)


def _mk_const(p: int, q: int = 1) -> _IRConst:
    g = math.gcd(p, q)
    p //= g
    q //= g
    if q < 0:
        p = -p
        q = -q
    return _IRConst(depth=0, has_pi=False, has_log=False, p=p, q=q)


def _mk_add(args: tuple[_IRNode, ...]) -> _IRNode:
    if not args:
        return _ZERO
    if len(args) == 1:
        return args[0]
    depth = max(a.depth for a in args)
    has_pi = any(a.has_pi for a in args)
    has_log = any(a.has_log for a in args)
    return _IRAdd(depth=depth, has_pi=has_pi, has_log=has_log, args=args)


def _mk_mul(args: tuple[_IRNode, ...]) -> _IRNode:
    if not args:
        return _ONE
    if len(args) == 1:
        return args[0]
    depth = max(a.depth for a in args)
    has_pi = any(a.has_pi for a in args)
    has_log = any(a.has_log for a in args)
    return _IRMul(depth=depth, has_pi=has_pi, has_log=has_log, args=args)


def _mk_pow_int(base: _IRNode, exponent: int) -> _IRNode:
    if exponent == 0:
        return _ONE
    if exponent == 1:
        return base
    return _IRPowInt(
        depth=base.depth,
        has_pi=base.has_pi,
        has_log=base.has_log,
        base=base,
        exponent=exponent,
    )


def _mk_exp(arg: _IRNode) -> _IRNode:
    if arg.has_pi or arg.depth + 1 > MAX_EXP_DEPTH:
        raise _UnsupportedExprError
    return _IRExp(
        depth=arg.depth + 1,
        has_pi=False,
        has_log=arg.has_log,
        arg=arg,
    )


def _mk_trig_exp(arg: _IRNode) -> _IRNode:
    if arg.has_pi or arg.depth + 1 > MAX_EXP_DEPTH:
        raise _UnsupportedExprError
    return _IRTrigExp(
        depth=arg.depth + 1,
        has_pi=False,
        has_log=arg.has_log,
        arg=arg,
    )


class _ASTLowerer:
    def __init__(self) -> None:
        self.memo: dict[int, _IRNode] = {}
        self.ln_memo: dict[int, _IRNode] = {}
        self.sym_keys: dict[Basic, str] = {}
        self.rationals: set[Fraction] = set()
        self.visited = 0

    def _register_rat(self, p: int, q: int) -> Fraction:
        if (
            abs(p).bit_length() > MAX_LOG_BASIS_BITS
            or abs(q).bit_length() > MAX_LOG_BASIS_BITS
        ):
            raise _UnsupportedExprError
        frac = Fraction(p, q)
        if frac <= 0:
            raise _UnsupportedExprError
        if frac != 1:
            self.rationals.add(frac)
        return frac

    def lower_ln(self, expr: Basic) -> _IRNode:
        key = id(expr)
        cached = self.ln_memo.get(key)
        if cached is not None:
            return cached

        if expr == E:
            res: _IRNode = _ONE
        elif isinstance(expr, Integer):
            val = int(expr)
            if val <= 0:
                raise _UnsupportedExprError
            if val == 1:
                res = _ZERO
            else:
                frac = self._register_rat(val, 1)
                res = _IRLogRat(depth=0, has_pi=False, has_log=True, value=frac)
        elif isinstance(expr, Rational):
            p_val, q_val = int(expr.p), int(expr.q)
            if p_val <= 0 or q_val <= 0:
                raise _UnsupportedExprError
            if p_val == q_val:
                res = _ZERO
            else:
                frac = self._register_rat(p_val, q_val)
                res = _IRLogRat(depth=0, has_pi=False, has_log=True, value=frac)
        elif isinstance(expr, exp):
            res = self.lower(expr.args[0])
        elif isinstance(expr, Pow):
            base, exp_arg = expr.args
            if base == E:
                res = self.lower(exp_arg)
            elif isinstance(base, Integer):
                b_val = int(base)
                if b_val <= 0:
                    raise _UnsupportedExprError
                w = self.lower(exp_arg)
                if b_val == 1:
                    res = _ZERO
                else:
                    frac = self._register_rat(b_val, 1)
                    log_node = _IRLogRat(
                        depth=0, has_pi=False, has_log=True, value=frac
                    )
                    res = _mk_mul((w, log_node))
            elif isinstance(base, Rational):
                p_val, q_val = int(base.p), int(base.q)
                if p_val <= 0 or q_val <= 0:
                    raise _UnsupportedExprError
                w = self.lower(exp_arg)
                if p_val == q_val:
                    res = _ZERO
                else:
                    frac = self._register_rat(p_val, q_val)
                    log_node = _IRLogRat(
                        depth=0, has_pi=False, has_log=True, value=frac
                    )
                    res = _mk_mul((w, log_node))
            else:
                raise _UnsupportedExprError
        else:
            raise _UnsupportedExprError

        self.ln_memo[key] = res
        return res

    def lower(self, expr: Basic) -> _IRNode:
        key = id(expr)
        cached = self.memo.get(key)
        if cached is not None:
            return cached

        self.visited += 1
        if self.visited > MAX_AST_NODES:
            raise _UnsupportedExprError

        if not isinstance(expr, Basic) or isinstance(
            expr,
            (
                MatrixBase,
                MatrixExpr,
                Relational,
                Set,
                Tuple,
                Float,
                UnevaluatedExpr,
                ImaginaryUnit,
            ),
        ):
            raise _UnsupportedExprError

        if expr in (nan, zoo, oo, -oo) or getattr(expr, "is_infinite", False):
            raise _UnsupportedExprError

        res: _IRNode
        if isinstance(expr, Integer):
            val = int(expr)
            if abs(val).bit_length() > MAX_LITERAL_BITS:
                raise _UnsupportedExprError
            res = _mk_const(val, 1)
        elif isinstance(expr, Rational):
            p_val, q_val = int(expr.p), int(expr.q)
            if (
                abs(p_val).bit_length() > MAX_LITERAL_BITS
                or abs(q_val).bit_length() > MAX_LITERAL_BITS
            ):
                raise _UnsupportedExprError
            res = _mk_const(p_val, q_val)
        elif expr == E:
            res = _mk_exp(_ONE)
        elif expr == pi:
            res = _IRVar(depth=0, has_pi=True, has_log=False, key="__pi__")
        elif isinstance(expr, Symbol):
            sym_key = self.sym_keys.get(expr)
            if sym_key is None:
                sym_key = f"s{len(self.sym_keys)}:{expr.name}"
                self.sym_keys[expr] = sym_key
            res = _IRVar(depth=0, has_pi=False, has_log=False, key=sym_key)
        elif isinstance(expr, Add):
            res = _mk_add(tuple(self.lower(a) for a in expr.args))
        elif isinstance(expr, Mul):
            res = _mk_mul(tuple(self.lower(a) for a in expr.args))
        elif isinstance(expr, Pow):
            base, exp_arg = expr.args
            if isinstance(exp_arg, Integer):
                k = int(exp_arg)
                if abs(k).bit_length() > MAX_LITERAL_BITS:
                    raise _UnsupportedExprError
                res = _mk_pow_int(self.lower(base), k)
            elif base == E:
                res = _mk_exp(self.lower(exp_arg))
            elif isinstance(base, (Integer, Rational)):
                p_val = int(base.p) if isinstance(base, Rational) else int(base)
                q_val = int(base.q) if isinstance(base, Rational) else 1
                if p_val <= 0 or q_val <= 0:
                    raise _UnsupportedExprError
                w = self.lower(exp_arg)
                if p_val == q_val:
                    res = _ONE
                else:
                    frac = self._register_rat(p_val, q_val)
                    log_node = _IRLogRat(
                        depth=0, has_pi=False, has_log=True, value=frac
                    )
                    res = _mk_exp(_mk_mul((w, log_node)))
            else:
                raise _UnsupportedExprError
        elif isinstance(expr, exp):
            res = _mk_exp(self.lower(expr.args[0]))
        elif isinstance(expr, log):
            if len(expr.args) == 1:
                res = self.lower_ln(expr.args[0])
            elif len(expr.args) == 2:
                num_ln = self.lower_ln(expr.args[0])
                den_ln = self.lower_ln(expr.args[1])
                if isinstance(den_ln, _IRConst) and den_ln.p == 0:
                    raise _UnsupportedExprError
                res = _mk_mul((num_ln, _mk_pow_int(den_ln, -1)))
            else:
                raise _UnsupportedExprError
        elif isinstance(expr, (sinh, cosh, tanh, coth, sech, csch)):
            w = self.lower(expr.args[0])
            ep = _mk_exp(w)
            em = _mk_pow_int(ep, -1)
            diff = _mk_add((ep, _mk_mul((_MINUS_ONE, em))))
            summ = _mk_add((ep, em))
            if isinstance(expr, sinh):
                res = _mk_mul((_HALF, diff))
            elif isinstance(expr, cosh):
                res = _mk_mul((_HALF, summ))
            elif isinstance(expr, tanh):
                res = _mk_mul((diff, _mk_pow_int(summ, -1)))
            elif isinstance(expr, coth):
                res = _mk_mul((summ, _mk_pow_int(diff, -1)))
            elif isinstance(expr, sech):
                res = _mk_mul((_TWO, _mk_pow_int(summ, -1)))
            else:
                res = _mk_mul((_TWO, _mk_pow_int(diff, -1)))
        elif isinstance(expr, (sin, cos, tan, cot, sec, csc)):
            w = self.lower(expr.args[0])
            tp = _mk_trig_exp(w)
            tm = _mk_pow_int(tp, -1)
            diff = _mk_add((tp, _mk_mul((_MINUS_ONE, tm))))
            summ = _mk_add((tp, tm))
            two_i_inv = _mk_pow_int(_mk_mul((_TWO, _IMAG)), -1)
            sin_node = _mk_mul((diff, two_i_inv))
            cos_node = _mk_mul((_HALF, summ))
            if isinstance(expr, sin):
                res = sin_node
            elif isinstance(expr, cos):
                res = cos_node
            elif isinstance(expr, tan):
                res = _mk_mul((sin_node, _mk_pow_int(cos_node, -1)))
            elif isinstance(expr, cot):
                res = _mk_mul((cos_node, _mk_pow_int(sin_node, -1)))
            elif isinstance(expr, sec):
                res = _mk_pow_int(cos_node, -1)
            else:
                res = _mk_pow_int(sin_node, -1)
        else:
            raise _UnsupportedExprError

        self.memo[key] = res
        return res


def _jet_eval(
    node: _IRNode,
    anchor: dict[str, Fraction],
    memo: dict[int, tuple[Fraction | None, dict[int, Fraction]]],
) -> tuple[Fraction | None, dict[int, Fraction]]:
    """Evaluate first-order Taylor jet in log-basis generators L_k at L = 0."""
    nid = id(node)
    cached = memo.get(nid)
    if cached is not None:
        return cached

    res: tuple[Fraction | None, dict[int, Fraction]]
    if isinstance(node, _IRConst):
        res = (Fraction(node.p, node.q), {})
    elif isinstance(node, _IRVar):
        res = (anchor.get(node.key, Fraction(0)), {})
    elif isinstance(node, _IRImag):
        res = (None, {})
    elif isinstance(node, _IRLogAtom):
        res = (Fraction(0), {node.atom_idx: Fraction(1)})
    elif isinstance(node, _IRAdd):
        val_acc: Fraction | None = Fraction(0)
        grad_acc: dict[int, Fraction] = {}
        for arg in node.args:
            v, g = _jet_eval(arg, anchor, memo)
            if val_acc is not None:
                val_acc = val_acc + v if v is not None else None
            for k, c in g.items():
                nv = grad_acc.get(k, Fraction(0)) + c
                if nv == 0:
                    grad_acc.pop(k, None)
                else:
                    grad_acc[k] = nv
        res = (val_acc, grad_acc)
    elif isinstance(node, _IRMul):
        val_acc = Fraction(1)
        grad_acc = {}
        for arg in node.args:
            v, g = _jet_eval(arg, anchor, memo)
            if not grad_acc and not g:
                val_acc = (
                    val_acc * v if (val_acc is not None and v is not None) else None
                )
            else:
                if (grad_acc and v is None) or (g and val_acc is None):
                    raise _UnsupportedExprError
                new_grad: dict[int, Fraction] = {}
                if v is not None and v != 0:
                    for k, c in grad_acc.items():
                        new_grad[k] = v * c
                if val_acc is not None and val_acc != 0:
                    for k, c in g.items():
                        nv = new_grad.get(k, Fraction(0)) + val_acc * c
                        if nv == 0:
                            new_grad.pop(k, None)
                        else:
                            new_grad[k] = nv
                grad_acc = new_grad
                val_acc = (
                    val_acc * v if (val_acc is not None and v is not None) else None
                )
        res = (val_acc, grad_acc)
    elif isinstance(node, _IRPowInt):
        v, g = _jet_eval(node.base, anchor, memo)
        k_exp = node.exponent
        if not g:
            if v is None:
                res = (None, {})
            else:
                if v == 0 and k_exp < 0:
                    raise ZeroDivisionError
                if abs(k_exp) > 64 and v not in (0, 1, -1):
                    res = (None, {})
                else:
                    res = (v**k_exp, {})
        else:
            if v is None or abs(k_exp) > 64:
                raise _UnsupportedExprError
            if v == 0:
                if k_exp < 0:
                    raise ZeroDivisionError
                if k_exp == 1:
                    res = (Fraction(0), g)
                else:
                    res = (Fraction(0), {})
            else:
                p_prev = v ** (k_exp - 1)
                factor = k_exp * p_prev
                res = (
                    p_prev * v,
                    {idx: factor * c for idx, c in g.items() if factor * c != 0},
                )
    elif isinstance(node, (_IRExp, _IRTrigExp)):
        v, g = _jet_eval(node.arg, anchor, memo)
        if g:
            raise _UnsupportedExprError
        if v == 0:
            res = (Fraction(1), {})
        else:
            res = (None, {})
    else:
        raise _UnsupportedExprError

    memo[nid] = res
    return res


def _bind_log_basis(
    node: _IRNode,
    atoms: list[int],
    decomp: dict[Fraction, tuple[tuple[int, int], ...]],
    anchor: dict[str, Fraction],
    memo: dict[int, _IRNode],
) -> _IRNode:
    """Replace _IRLogRat by coprime log-basis atoms and extract integer B_k^m prefactors from _IRExp."""
    if not node.has_log:
        return node
    nid = id(node)
    cached = memo.get(nid)
    if cached is not None:
        return cached

    res: _IRNode
    if isinstance(node, _IRLogRat):
        terms: list[_IRNode] = []
        for idx, mult in decomp[node.value]:
            atom_node = _IRLogAtom(depth=0, has_pi=False, has_log=True, atom_idx=idx)
            terms.append(
                atom_node if mult == 1 else _mk_mul((_mk_const(mult, 1), atom_node))
            )
        res = _mk_add(tuple(terms))
    elif isinstance(node, _IRAdd):
        res = _mk_add(
            tuple(_bind_log_basis(a, atoms, decomp, anchor, memo) for a in node.args)
        )
    elif isinstance(node, _IRMul):
        res = _mk_mul(
            tuple(_bind_log_basis(a, atoms, decomp, anchor, memo) for a in node.args)
        )
    elif isinstance(node, _IRPowInt):
        res = _mk_pow_int(
            _bind_log_basis(node.base, atoms, decomp, anchor, memo),
            node.exponent,
        )
    elif isinstance(node, _IRExp):
        bound_arg = _bind_log_basis(node.arg, atoms, decomp, anchor, memo)
        if not bound_arg.has_log:
            res = _mk_exp(bound_arg)
        else:
            _, grad = _jet_eval(bound_arg, anchor, {})
            if not grad:
                res = _mk_exp(bound_arg)
            else:
                prefactors: list[_IRNode] = []
                sub_terms: list[_IRNode] = [bound_arg]
                for idx, coeff in sorted(grad.items()):
                    if coeff.denominator != 1:
                        # Fractional power of rational (e.g. sqrt(2)) -> algebraic radical
                        raise _UnsupportedExprError
                    m = int(coeff.numerator)
                    if m != 0:
                        prefactors.append(_mk_pow_int(_mk_const(atoms[idx], 1), m))
                        atom_node = _IRLogAtom(
                            depth=0, has_pi=False, has_log=True, atom_idx=idx
                        )
                        sub_terms.append(_mk_mul((_mk_const(-m, 1), atom_node)))
                rem_arg = _mk_add(tuple(sub_terms))
                res = _mk_mul((*prefactors, _mk_exp(rem_arg)))
    elif isinstance(node, _IRTrigExp):
        bound_arg = _bind_log_basis(node.arg, atoms, decomp, anchor, memo)
        res = _mk_trig_exp(bound_arg)
    else:
        res = node

    memo[nid] = res
    return res


def _bind_pair_log_basis(
    ir_a: _IRNode,
    ir_b: _IRNode,
    atoms: list[int],
    decomp: dict[Fraction, tuple[tuple[int, int], ...]],
    var_keys: list[str],
) -> tuple[_IRNode, _IRNode]:
    anchors = (
        {k: Fraction(0) for k in var_keys},
        {k: Fraction(idx + 2) for idx, k in enumerate(var_keys)},
        {k: Fraction(-(idx + 3)) for idx, k in enumerate(var_keys)},
    )
    for anchor in anchors:
        try:
            memo: dict[int, _IRNode] = {}
            bound_a = _bind_log_basis(ir_a, atoms, decomp, anchor, memo)
            bound_b = _bind_log_basis(ir_b, atoms, decomp, anchor, memo)
            return bound_a, bound_b
        except ZeroDivisionError:
            continue
    raise _UnsupportedExprError


def _derive_residue(tag: str, chain_idx: int, level: int, salt: int, p: int) -> int:
    payload = f"{chain_idx}:{level}:{salt}:{tag}".encode()
    digest = hashlib.blake2b(payload, digest_size=16).digest()
    val = int.from_bytes(digest, "big") % (p - 3)
    return val + 2


def _eval_ir_mod(
    root_a: _IRNode,
    root_b: _IRNode,
    top_level: int,
    chain: tuple[int, ...],
    gens: tuple[int, ...],
    imags: tuple[int, ...],
    chain_idx: int,
    salt: int,
) -> tuple[int, int]:
    memo: dict[tuple[int, int], int] = {}

    def ev(node: _IRNode, level: int) -> int:
        key = (id(node), level)
        cached = memo.get(key)
        if cached is not None:
            return cached

        p = chain[level]
        res: int
        if isinstance(node, _IRConst):
            num = node.p % p
            if node.q == 1:
                res = num
            else:
                den = node.q % p
                if den == 0:
                    raise _ModularSingularError
                res = (num * pow(den, -1, p)) % p
        elif isinstance(node, _IRVar):
            res = _derive_residue(f"v:{node.key}", chain_idx, level, salt, p)
        elif isinstance(node, _IRLogAtom):
            res = _derive_residue(f"l:{node.atom_idx}", chain_idx, level, salt, p)
        elif isinstance(node, _IRImag):
            res = imags[level]
        elif isinstance(node, _IRAdd):
            acc = 0
            for arg in node.args:
                acc += ev(arg, level)
            res = acc % p
        elif isinstance(node, _IRMul):
            acc = 1
            for arg in node.args:
                acc = (acc * ev(arg, level)) % p
            res = acc
        elif isinstance(node, _IRPowInt):
            base_val = ev(node.base, level)
            k = node.exponent
            if k >= 0:
                res = pow(base_val, k, p)
            else:
                if base_val == 0:
                    raise _ModularSingularError
                res = pow(pow(base_val, -1, p), -k, p)
        elif isinstance(node, _IRExp):
            if level <= 0:
                raise _UnsupportedExprError
            u_val = ev(node.arg, level - 1)
            res = pow(gens[level], u_val, p)
        elif isinstance(node, _IRTrigExp):
            if level <= 0:
                raise _UnsupportedExprError
            p_prev = chain[level - 1]
            u_val = (imags[level - 1] * ev(node.arg, level - 1)) % p_prev
            res = pow(gens[level], u_val, p)
        else:
            raise _UnsupportedExprError

        memo[key] = res
        return res

    return ev(root_a, top_level), ev(root_b, top_level)


def modular_symbolic_eq(a: Basic | MatrixBase, b: Basic | MatrixBase) -> bool | None:
    """Decide symbolic equivalence of a and b over prime Cunningham chains.

    Returns:
        True if a and b are certified symbolically equal,
        False if certified non-equal,
        None if either expression uses unsupported constructs (caller should
        fall back to sympy.simplify).
    """
    try:
        lowerer = _ASTLowerer()
        ir_a = lowerer.lower(a)  # type: ignore[arg-type]
        ir_b = lowerer.lower(b)  # type: ignore[arg-type]

        if lowerer.rationals:
            atoms, decomp = _coprime_log_basis(sorted(lowerer.rationals))
            var_keys = sorted(lowerer.sym_keys.values())
            if ir_a.has_pi or ir_b.has_pi:
                var_keys.append("__pi__")
            ir_a, ir_b = _bind_pair_log_basis(ir_a, ir_b, atoms, decomp, var_keys)

        top_level = max(ir_a.depth, ir_b.depth)
        if top_level > MAX_EXP_DEPTH:
            return None

        evaluated_chains = 0
        for chain_idx, (chain, gens, imags) in enumerate(_PRIME_CHAINS):
            matched_on_chain = False
            for salt in (0, 1):
                try:
                    va, vb = _eval_ir_mod(
                        ir_a,
                        ir_b,
                        top_level,
                        chain,
                        gens,
                        imags,
                        chain_idx,
                        salt,
                    )
                except _ModularSingularError:
                    continue
                if va != vb:
                    return False
                matched_on_chain = True
                break
            if matched_on_chain:
                evaluated_chains += 1

        if evaluated_chains < 2:
            # Identically zero denominator or degenerate pole across chains
            return None
        return True
    except _UnsupportedExprError:
        return None
    except Exception:
        return None
