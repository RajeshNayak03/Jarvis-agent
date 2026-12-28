"""Safe arithmetic. It never uses eval: it only understands numbers and + - * / // % **."""

import ast
import operator

from pydantic import BaseModel, ConfigDict, Field

from researchai.tools.registry import Tool, ToolError, ToolResult

MAX_RESULT = 1e100
MAX_EXPONENT = 100

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class CalculatorArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(
        min_length=1,
        max_length=200,
        description="Arithmetic using numbers and + - * / // % ** ( ). Example: 0.185 * 72340",
    )


def _evaluate(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        result = node.value
    elif isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
        result = OPERATORS[type(node.op)](_evaluate(node.operand))
    elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ToolError(f"Exponents above {MAX_EXPONENT} are not allowed.")
        result = OPERATORS[type(node.op)](left, right)
    else:
        raise ToolError("Only numbers and + - * / // % ** ( ) are allowed, without commas.")

    if isinstance(result, complex):
        raise ToolError("The result is not a real number.")
    if abs(result) > MAX_RESULT:
        raise ToolError("The number is too large.")
    return result


def calculate(args: CalculatorArgs) -> ToolResult:
    try:
        result = _evaluate(ast.parse(args.expression.strip(), mode="eval").body)
    except (SyntaxError, ValueError) as error:
        raise ToolError("That is not a valid arithmetic expression.") from error
    except ZeroDivisionError as error:
        raise ToolError("Division by zero is not possible.") from error
    except OverflowError as error:
        raise ToolError("The number is too large.") from error
    # 15 digits hides rounding noise such as 0.1 + 0.2 = 0.30000000000000004
    return ToolResult(format(result, ".15g") if isinstance(result, float) else str(result))


calculator = Tool(
    name="calculator",
    description="Calculates an arithmetic expression exactly. Use it for any calculation.",
    args_model=CalculatorArgs,
    run=calculate,
)
