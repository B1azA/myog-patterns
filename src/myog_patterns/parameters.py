"""Safe evaluation of parametric pattern expressions.

Expressions use a small arithmetic language shared by the editor and future
command-line tools::

    W = 300
    half = W / 2
    r = min(W, H) / 6
    angle = 45
    dx = 10 * cos(angle)

Allowed syntax is limited to numeric constants, variable names, ``+``, ``-``,
``*``, ``/``, ``**``, unary ``+``/``-``, parentheses and calls to the whitelisted
functions ``min``, ``max``, ``abs``, ``sqrt``, ``sin``, ``cos`` and ``tan``.
Angles are in degrees and ``pi`` is available as a constant.  No attributes,
subscripts, strings, booleans or Python calls can be evaluated.
"""

from __future__ import annotations

import ast
import keyword
import math
import numbers
from collections.abc import Mapping
from typing import Any

__all__ = ["ExpressionError", "evaluate_expression", "evaluate_variables"]


class ExpressionError(ValueError):
    """Invalid expression or variable definition with optional context."""

    def __init__(self, message: str, *, variable: str | None = None, expression: str | None = None):
        self.variable = variable
        self.expression = expression
        if variable is not None and expression is not None:
            text = f"variable {variable!r}: invalid expression {expression!r}: {message}"
        elif variable is not None:
            text = f"variable {variable!r}: {message}"
        elif expression is not None:
            text = f"invalid expression {expression!r}: {message}"
        else:
            text = message
        super().__init__(text)


def _functions() -> dict[str, Any]:
    def _sqrt(value: float) -> float:
        if value < 0.0:
            raise ExpressionError("sqrt() argument must be non-negative")
        return math.sqrt(value)

    def _sin(value: float) -> float:
        return math.sin(math.radians(value))

    def _cos(value: float) -> float:
        return math.cos(math.radians(value))

    def _tan(value: float) -> float:
        angle = float(value)
        if abs(math.cos(math.radians(angle))) < 1e-15:
            raise ExpressionError(f"tan() is undefined for {angle:g} degrees")
        return math.tan(math.radians(angle))

    return {
        "min": lambda *args: min(args),
        "max": lambda *args: max(args),
        "abs": abs,
        "sqrt": _sqrt,
        "sin": _sin,
        "cos": _cos,
        "tan": _tan,
    }


_FUNCTIONS = _functions()
_CONSTANTS: dict[str, float] = {"pi": math.pi}


def _check_name(name: Any, *, what: str) -> str:
    if not isinstance(name, str) or not name:
        raise ExpressionError(f"{what} name must be a non-empty string")
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ExpressionError(f"{what} name {name!r} is not a valid identifier")
    if name.startswith("__"):
        raise ExpressionError(f"{what} name {name!r} must not start with '__'")
    if name in _FUNCTIONS or name in _CONSTANTS:
        raise ExpressionError(f"{what} name {name!r} is reserved for a built-in function or constant")
    return name


def _as_finite_number(value: Any, *, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ExpressionError(f"{what} must be a real number, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ExpressionError(f"{what} must be finite, got {value!r}")
    return number


def _parse_expression(expression: Any, *, variable: str | None = None) -> tuple[ast.Expression, str]:
    def fail(message: str, text: str | None = None) -> ExpressionError:
        return ExpressionError(message, variable=variable, expression=text)

    if isinstance(expression, bool) or isinstance(expression, numbers.Real):
        number = _as_finite_number(expression, what="value")
        return ast.Expression(body=ast.Constant(value=number)), repr(number)
    if not isinstance(expression, str):
        raise fail(f"expression must be a string or number, got {expression!r}")
    text = expression.strip()
    if not text:
        raise fail("expression is empty", text)
    if len(text) > 4000:
        raise fail("expression is too long", text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        detail = exc.msg or "syntax error"
        raise fail(f"syntax error: {detail}", text) from None
    if sum(1 for _ in ast.walk(tree)) > 1000:
        raise fail("expression is too complex", text)
    return tree, text


_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


def _collect_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    if isinstance(node, ast.Name):
        names.add(node.id)
        return names
    if isinstance(node, ast.Call):
        for arg in node.args:
            names.update(_collect_names(arg))
        return names
    for child in ast.iter_child_nodes(node):
        names.update(_collect_names(child))
    return names


def _evaluate_ast(
    tree: ast.Expression,
    scope: Mapping[str, float],
    *,
    text: str,
    variable: str | None,
) -> float:
    def fail(message: str) -> ExpressionError:
        return ExpressionError(message, variable=variable, expression=text)

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise fail("only numeric constants are allowed")
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in scope:
                return scope[node.id]
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            if node.id in _FUNCTIONS:
                raise fail(f"function {node.id!r} must be called with parentheses")
            raise fail(f"unknown variable {node.id!r}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
                name = node.func.id if isinstance(node.func, ast.Name) else "expression"
                raise fail(f"only these functions are allowed: {', '.join(sorted(_FUNCTIONS))}; got {name!r}")
            if node.keywords:
                raise fail("keyword arguments are not allowed")
            function = _FUNCTIONS[node.func.id]
            args = [ev(arg) for arg in node.args]
            if node.func.id in ("min", "max"):
                if not args:
                    raise fail(f"{node.func.id}() needs at least one argument")
            elif len(args) != 1:
                raise fail(f"{node.func.id}() takes exactly one argument")
            try:
                value = function(*args)
            except ExpressionError as exc:
                raise fail(str(exc)) from None
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                raise fail(str(exc)) from None
            return float(value)
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, _ALLOWED_UNARYOPS):
                raise fail("only unary + and - are allowed")
            value = ev(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, _ALLOWED_BINOPS):
                raise fail("only +, -, *, / and ** operators are allowed")
            left = ev(node.left)
            right = ev(node.right)
            try:
                if isinstance(node.op, ast.Add):
                    value = left + right
                elif isinstance(node.op, ast.Sub):
                    value = left - right
                elif isinstance(node.op, ast.Mult):
                    value = left * right
                elif isinstance(node.op, ast.Div):
                    if right == 0.0:
                        raise fail("division by zero")
                    value = left / right
                else:
                    if abs(right) > 1000.0 and abs(left) not in (0.0, 1.0):
                        raise fail("exponent is too large")
                    value = left**right
            except ExpressionError:
                raise
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                raise fail(str(exc) or "arithmetic error") from None
            if isinstance(value, complex):
                raise fail("result is not a real number")
            return float(value)
        raise fail(f"unsupported syntax: {type(node).__name__}")

    result = ev(tree)
    if isinstance(result, complex) or not math.isfinite(float(result)):
        raise fail("result is not a finite real number")
    return float(result)


def evaluate_expression(expression: str | int | float, variables: Mapping[str, float] | None = None) -> float:
    """Evaluate one arithmetic expression using already resolved numeric variables.

    Parameters are interpreted in project units; this function performs no unit
    conversion.  ``variables`` must map names to finite real numbers.  Use
    :func:`evaluate_variables` to resolve variables whose values are expression
    strings.  Raises :class:`ExpressionError` (a ``ValueError`` subclass) for
    unknown names, disallowed syntax, arithmetic errors and non-finite results.
    """
    scope = _normalize_scope(variables)
    tree, text = _parse_expression(expression)
    return _evaluate_ast(tree, scope, text=text, variable=None)


def _normalize_scope(variables: Mapping[str, Any] | None) -> dict[str, float]:
    if variables is None:
        return {}
    if not isinstance(variables, Mapping):
        raise ExpressionError("variables must be a mapping of names to numbers")
    scope: dict[str, float] = {}
    for name, value in variables.items():
        key = _check_name(name, what="variable")
        if isinstance(value, str):
            raise ExpressionError(f"variable {key!r} has an unresolved expression; use evaluate_variables() first")
        scope[key] = _as_finite_number(value, what=f"variable {key!r}")
    return scope


def evaluate_variables(
    variables: Mapping[str, str | int | float],
    *,
    base: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Resolve a mapping of variable definitions to finite floats.

    Values are expression strings or numbers in project units.  Names from
    ``base`` (already resolved numeric values) are available to the new
    definitions and are included in the returned scope; definitions in
    ``variables`` shadow names from ``base``.  Dependencies are resolved
    regardless of definition order and cycles raise :class:`ExpressionError`
    with the dependency chain.
    """
    if not isinstance(variables, Mapping):
        raise ExpressionError("variables must be a mapping of names to expressions or numbers")
    base_values: dict[str, float] = {}
    if base is not None:
        if not isinstance(base, Mapping):
            raise ExpressionError("base variables must be a mapping of names to numbers")
        for name, value in base.items():
            key = _check_name(name, what="variable")
            base_values[key] = _as_finite_number(value, what=f"variable {key!r}")

    normalized: dict[str, Any] = {}
    for name, value in variables.items():
        key = _check_name(name, what="variable")
        normalized[key] = value

    scope = {name: value for name, value in base_values.items() if name not in normalized}
    states: dict[str, int] = {}  # 0 = visiting, 1 = done
    stack: list[str] = []
    parsed: dict[str, tuple[ast.Expression, str, set[str]]] = {}

    def prepare(name: str) -> tuple[ast.Expression, str, set[str]]:
        if name in parsed:
            return parsed[name]
        raw = normalized[name]
        if isinstance(raw, bool) or not isinstance(raw, (str, numbers.Real)):
            raise ExpressionError(
                f"variable {name!r}: definition must be an expression string or number, got {raw!r}"
            )
        if isinstance(raw, numbers.Real):
            number = _as_finite_number(raw, what=f"variable {name!r}")
            tree = ast.Expression(body=ast.Constant(value=number))
            text = repr(number)
            names: set[str] = set()
        else:
            tree, text = _parse_expression(raw, variable=name)
            names = _collect_names(tree)
        prepared = (tree, text, names)
        parsed[name] = prepared
        return prepared

    def resolve(name: str) -> float:
        if name in scope:
            return scope[name]
        state = states.get(name)
        if state == 1:
            return scope[name]
        if state == 0:
            start = stack.index(name)
            chain = " -> ".join(stack[start:] + [name])
            raise ExpressionError(f"cyclic variable dependency: {chain}")
        states[name] = 0
        stack.append(name)
        try:
            tree, text, names = prepare(name)
            for dependency in sorted(names):
                if dependency in normalized:
                    resolve(dependency)
                elif dependency not in scope and dependency not in _CONSTANTS and dependency not in _FUNCTIONS:
                    raise ExpressionError(
                        f"unknown variable {dependency!r}", variable=name, expression=text
                    )
            value = _evaluate_ast(tree, scope, text=text, variable=name)
        finally:
            stack.pop()
        scope[name] = value
        states[name] = 1
        return value

    for variable_name in normalized:
        resolve(variable_name)
    return scope
