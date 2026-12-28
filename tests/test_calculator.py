import pytest

from researchai.tools.calculator import calculator
from researchai.tools.registry import ToolError, ToolRegistry


def run(expression):
    tool, args = ToolRegistry(calculator).prepare("calculator", {"expression": expression})
    return tool.run(args).text


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("48273 * 9164", "442373772"),
        (" 0.185 * 72340 ", "13382.9"),
        ("0.1 + 0.2", "0.3"),
        ("(2 + 3) * -4", "-20"),
        ("7 // 2 + 7 % 2", "4"),
        ("2 ** 10", "1024"),
    ],
)
def test_correct_answers(expression, expected):
    assert run(expression) == expected


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("1 / 0", "Division by zero"),
        ("2 +", "not a valid"),
        ("72,340 * 2", "without commas"),
        ("9 ** 9 ** 9", "Exponents above"),
        ("(999999 ** 100) ** 100", "too large"),
        ("1e999", "too large"),
        ("(-8) ** 0.5", "not a real number"),
        ("__import__('os').system('dir')", "Only numbers"),
        ("open('.env').read()", "Only numbers"),
        ("'a' * 99", "Only numbers"),
        ("True + 1", "Only numbers"),
        ("", "Invalid arguments"),
        ("1+" * 200 + "1", "Invalid arguments"),
    ],
)
def test_refused_expressions(expression, message):
    with pytest.raises(ToolError, match=message):
        run(expression)
