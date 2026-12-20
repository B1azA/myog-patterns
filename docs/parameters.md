# Parametric expressions

The `myog_patterns.parameters` module evaluates small, safe arithmetic
expressions used for parametric pattern definitions. It is shared by the
editor and command-line tools: define named values (for example panel width,
seam allowance or a corner radius) and compute coordinates or construction
parameters from them before building a `Piece`.

```python
from myog_patterns import evaluate_expression, evaluate_variables

globals_ = evaluate_variables({
    "W": 300,
    "H": 120,
    "half": "W / 2",
})

local = evaluate_variables(
    {
        "W": 280,                  # shadows global W
        "r": "min(W, H) / 12",     # 10.0
        "angle": 45,
        "dx": "10 * cos(angle)",   # 7.071...
    },
    base=globals_,
)

print(globals_)                         # {'W': 300.0, 'H': 120.0, 'half': 150.0}
print(local)                            # includes base + local values, with W = 280.0
print(evaluate_expression("half + dx", local))
```

## API

| Call | Description |
| --- | --- |
| `evaluate_expression(expression, variables=None) -> float` | Evaluate one expression (string or number). `variables` must already contain resolved finite numbers. |
| `evaluate_variables(variables, *, base=None) -> dict[str, float]` | Resolve variable definitions (expression strings or numbers) into finite floats. Dependencies are resolved in any definition order. Returns `base` plus the resolved variables, with local definitions shadowing `base`. |
| `ExpressionError(ValueError)` | Raised for invalid expressions, variables, syntax and arithmetic errors; carries optional `.variable` and `.expression` context. |

In `evaluate_variables`, every name from `base` is available to the local
definitions, and the returned scope includes both `base` and local values.
Local definitions shadow names from `base`; a local definition such as
`"W": "W + 1"` refers to its own local definition and is reported as a cycle
(`cyclic variable dependency: W -> W`).

## Syntax and functions

Expressions use Python-like arithmetic syntax on numeric values:

| Form | Meaning |
| --- | --- |
| `42`, `2.5`, `1e-3` | Numeric literals. |
| `name` | Variable from the current scope, or the constant `pi`. |
| `+`, `-`, `*`, `/`, `**` | Arithmetic operators with normal Python precedence and associativity (`**` binds tighter than unary minus: `-2 ** 2 == -4`). |
| unary `+`, `-` | Sign of a value. |
| `( ... )` | Grouping. |
| `pi` | `math.pi` (3.141592653589793). |

| Function | Meaning |
| --- | --- |
| `min(a, b, ...)` | Smallest of one or more numeric arguments. |
| `max(a, b, ...)` | Largest of one or more numeric arguments. |
| `abs(x)` | Absolute value. |
| `sqrt(x)` | Square root; `x` must be non-negative. |
| `sin(x)` | Sine of `x` in **degrees**. |
| `cos(x)` | Cosine of `x` in **degrees**. |
| `tan(x)` | Tangent of `x` in **degrees**; undefined at `90 + k * 180`. |

Trigonometric functions expect degrees, not radians. Use `pi` when converting,
for example `sin(90)` is `1.0` and `180 / pi` converts radians to degrees.

Variable names must be valid Python identifiers, must not be Python keywords,
must not start with `__`, and must not reuse a built-in name: `pi`, `min`,
`max`, `abs`, `sqrt`, `sin`, `cos`, `tan`.

## Error handling

All failures raise `ExpressionError`, a subclass of `ValueError`. When the
error comes from a variable definition, `.variable` holds the variable name
and `.expression` holds the raw expression text.

```python
from myog_patterns import ExpressionError, evaluate_expression, evaluate_variables

try:
    evaluate_expression("H / 2", {"W": 300})
except ExpressionError as exc:
    print(exc)                  # invalid expression 'H / 2': unknown variable 'H'
    print(exc.expression)       # "H / 2"

try:
    evaluate_variables({"A": "B + 1", "B": "A - 3"})
except ExpressionError as exc:
    print(exc)                  # cyclic variable dependency: A -> B -> A

try:
    evaluate_variables({"seam": "1 +"})
except ExpressionError as exc:
    print(exc.variable)         # "seam"
    print(exc.expression)       # "1 +"
```

Typical errors include:

- **Unknown variable**: `unknown variable 'H'` (for variables, the message also
  names the defining variable and expression).
- **Cycles**: `cyclic variable dependency: A -> B -> A`, with the dependency
  chain.
- **Invalid syntax**: syntax errors, empty expressions, unsupported nodes,
  disallowed operators, wrong function argument counts or negative `sqrt`.
- **Non-finite**: division by zero, complex results, `NaN` or infinite values,
  and variable values that are not finite real numbers. Boolean values and
  unresolved expression strings passed to `evaluate_expression` are rejected.
- **Invalid names**: empty names, non-identifiers, keywords, `__` prefixes and
  reserved built-ins.

## Safety

Expressions are parsed with Python's `ast.parse(..., mode="eval")` and then
evaluated by a private walker over an explicit allowlist. Only `Expression`,
numeric `Constant`, `Name`, whitelisted `Call`, unary `+`/`-` and binary
`+`, `-`, `*`, `/`, `**` nodes are accepted. Attribute access, subscripts,
strings, booleans, containers, comparisons, conditionals, lambdas, comprehensions
and arbitrary Python calls or keyword arguments are rejected without executing
any user code. Expressions longer than 4000 characters, excessively complex
ASTs and unsafe exponents are rejected as well.

## Units

All values are plain numbers in the active **project unit** (`mm`, `cm` or
`inch`). The evaluator performs no unit conversion and does not inspect the
current unit setting: if the project is in centimetres, write `W = 30` and the
result is `30.0` centimetres. Resolve expressions to numbers first and pass
them to `Piece`, `Notch`, `Sheet` and the other geometry APIs exactly as you
would pass literal values.

## Limitations

- No unit conversion happens inside the evaluator; values are interpreted only
  in the project unit chosen by the caller.
- Expressions are stored raw by the editor. The evaluator does not rewrite or
  validate `Piece` arguments itself; the caller resolves expressions with
  `evaluate_variables` / `evaluate_expression` and passes the resulting
  numbers to the library.
- Supported syntax is intentionally small: no `//`, `%`, comparisons,
  conditionals, strings, booleans or Python functions beyond the whitelist.
- Variables are scoped to the mapping passed in; there is no implicit global
  state. Pass a resolved scope via `base=` for piece-local definitions.
