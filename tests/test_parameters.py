import math

import pytest

from myog_patterns import ExpressionError, evaluate_expression, evaluate_variables


def test_arithmetic_and_precedence() -> None:
    assert evaluate_expression("2 + 3 * 4") == 14.0
    assert evaluate_expression("(2 + 3) * 4") == 20.0
    assert evaluate_expression("2 ** 3 ** 2") == 512.0
    assert evaluate_expression("-2 ** 2") == -4.0
    assert evaluate_expression("+5 - -2") == 7.0
    assert evaluate_expression("7 / 2") == 3.5


def test_numeric_inputs_and_whitespace() -> None:
    assert evaluate_expression("  W / 2  ", {"W": 300}) == 150.0
    assert evaluate_expression(42) == 42.0
    assert evaluate_expression("42") == 42.0


def test_functions_and_constants_in_degrees() -> None:
    scope = {"W": 300, "H": 120}
    assert evaluate_expression("min(W, H) + max(W, H)", scope) == 420.0
    assert evaluate_expression("max(W)", scope) == 300.0
    assert evaluate_expression("min(5, 3, 9)") == 3.0
    assert evaluate_expression("abs(-12.5)") == 12.5
    assert evaluate_expression("sqrt(81)") == 9.0
    assert math.isclose(evaluate_expression("sin(30)"), 0.5)
    assert math.isclose(evaluate_expression("cos(60)"), 0.5)
    assert math.isclose(evaluate_expression("tan(45)"), 1.0)
    assert evaluate_expression("pi") == pytest.approx(math.pi)
    assert math.isclose(evaluate_expression("sin(90)"), 1.0)
    assert math.isclose(evaluate_expression("cos(180)"), -1.0)
    assert math.isclose(evaluate_expression("180 / pi"), 180.0 / math.pi)


def test_unknown_variable_has_name_and_expression() -> None:
    with pytest.raises(ExpressionError, match="invalid expression 'H / 2'.*unknown variable 'H'") as info:
        evaluate_expression("H / 2", {"W": 300})
    assert "H / 2" in str(info.value)


def test_syntax_and_disallowed_constructs() -> None:
    invalid = [
        "",
        "   ",
        "1 +",
        "__import__('os')",
        "open('x')",
        "W.real",
        "W[0]",
        "lambda: 1",
        "[1, 2][0]",
        "{'a': 1}",
        "'text'",
        "True + 1",
        "None",
        "W if W else 0",
        "1 < 2",
        "W // 2",
        "W % 2",
        "~1",
        "not W",
        "sin(W, 2)",
        "sin(x=30)",
        "min()",
        "abs(1, 2)",
        "sqrt(-1)",
        "1 / 0",
        "0 ** -1",
        "(-1) ** 0.5",
        "tan(90)",
        "10 ** 10000",
    ]
    for expression in invalid:
        with pytest.raises(ExpressionError):
            evaluate_expression(expression, {"W": 10})


def test_invalid_non_finite_values_and_names() -> None:
    with pytest.raises(ExpressionError):
        evaluate_expression("W", {"W": float("nan")})
    with pytest.raises(ExpressionError):
        evaluate_expression("W", {"W": float("inf")})
    with pytest.raises(ExpressionError):
        evaluate_expression("W", {"W": "10"})
    with pytest.raises(ExpressionError):
        evaluate_expression("W", {"W": True})
    for name in ["", "1abc", "a-b", "class", "pi", "min", "__x"]:
        with pytest.raises(ExpressionError):
            evaluate_variables({name: "1"})


def test_variables_resolve_out_of_order_and_return_scope() -> None:
    scope = evaluate_variables(
        {
            "half": "W / 2",
            "W": "300",
            "r": "min(W, H) / 6",
            "H": "120",
            "small": "sqrt(half + 25)",
        }
    )
    assert scope == {"half": 150.0, "W": 300.0, "r": 20.0, "H": 120.0, "small": pytest.approx(5 * math.sqrt(7))}
    assert isinstance(scope["W"], float)


def test_numeric_definitions_and_base_values() -> None:
    globals_ = evaluate_variables({"W": 300, "H": "W / 2"})
    assert globals_ == {"W": 300.0, "H": 150.0}
    local = evaluate_variables({"margin": "W / 10", "extra": "H + 10", "note": 7}, base=globals_)
    assert local == {"W": 300.0, "H": 150.0, "margin": 30.0, "extra": 160.0, "note": 7.0}


def test_local_variable_shadows_global_and_self_reference_is_cycle() -> None:
    globals_ = evaluate_variables({"W": 300, "H": 100})
    local = evaluate_variables({"W": 120, "H": "W / 2"}, base=globals_)
    assert local == {"W": 120.0, "H": 60.0}
    with pytest.raises(ExpressionError, match="cyclic variable dependency: W -> W"):
        evaluate_variables({"W": "W + 1"}, base=globals_)


def test_cyclic_dependencies_report_chain() -> None:
    with pytest.raises(ExpressionError, match=r"cyclic variable dependency: A -> B -> C -> A"):
        evaluate_variables({"A": "B + 1", "B": "C * 2", "C": "A - 3"})


def test_unknown_dependency_in_variables() -> None:
    with pytest.raises(ExpressionError, match=r"variable 'A': invalid expression 'B \+ 1': unknown variable 'B'"):
        evaluate_variables({"A": "B + 1"})


def test_syntax_error_reports_variable() -> None:
    with pytest.raises(ExpressionError, match=r"variable 'A': invalid expression '1 \+'") as info:
        evaluate_variables({"A": "1 +"})
    assert info.value.variable == "A"
    assert info.value.expression == "1 +"


def test_variables_accept_bool_rejection() -> None:
    with pytest.raises(ExpressionError):
        evaluate_variables({"A": True})


def test_constants_and_functions_are_not_collected_as_dependencies() -> None:
    scope = evaluate_variables({"a": "sin(angle) * radius", "angle": "30", "radius": "2"})
    assert scope["a"] == pytest.approx(1.0)


def test_long_expressions_and_deep_nesting_are_rejected() -> None:
    with pytest.raises(ExpressionError, match="too long"):
        evaluate_expression("1 + " * 2000 + "1")
    nested = "(" * 1100 + "1" + ")" * 1100
    with pytest.raises(ExpressionError):
        evaluate_expression(nested)
