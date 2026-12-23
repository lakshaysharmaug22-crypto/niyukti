"""A calculator the model has to use. It writes the sum, this works it out, to the paisa.

Every number in a sum must already be in the case: in the message, a record or a rule. A model that
misremembers 239.25 as 239.50 is caught here and not in the customer's accounts.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.])(?<![A-Za-z]-)\d[\d,]*(?:\.\d+)?")  # but not the digits of DP-80013
DATE = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?")
_PLAIN = {Decimal(0), Decimal(1), Decimal(100)}  # 100 so that 70% can be written as 70 / 100
_LONGEST = 200


class BadSum(ValueError):
    pass


def numbers(text: str) -> set[Decimal]:
    out = set()
    for n in NUMBER.findall(DATE.sub(" ", text)):
        try:
            out.add(Decimal(n.replace(",", "")))
        except InvalidOperation:
            continue
    return out


def work_out(sum_: str, seen: Iterable[Decimal]) -> Decimal:
    """Allows + - * / and brackets, min, max and percent(amount, rate). Nothing else runs."""
    allowed = set(seen) | _PLAIN
    if len(sum_) > _LONGEST:
        raise BadSum("the sum is too long")
    try:
        tree = ast.parse(sum_.strip(), mode="eval").body
    except SyntaxError:
        raise BadSum(f"cannot read “{sum_}”; write 20000, not 20,000") from None

    def value(node: ast.AST) -> Decimal:
        match node:
            case ast.Tuple():
                raise BadSum("write 20000, not 20,000")
            case ast.Constant(value=bool()):
                raise BadSum("only numbers are allowed")
            case ast.Constant(value=int() | float() as v):
                n = Decimal(str(v))
                if n not in allowed:
                    raise BadSum(f"{n:f} is not in the message, the records or the rules")
                return n
            case ast.UnaryOp(op=ast.USub(), operand=x):
                return -value(x)
            case ast.BinOp(left=a, op=ast.Add(), right=b):
                return value(a) + value(b)
            case ast.BinOp(left=a, op=ast.Sub(), right=b):
                return value(a) - value(b)
            case ast.BinOp(left=a, op=ast.Mult(), right=b):
                return value(a) * value(b)
            case ast.BinOp(left=a, op=ast.Div(), right=b):
                below = value(b)
                if below == 0:
                    raise BadSum("cannot divide by zero")
                return value(a) / below
            case ast.Call(func=ast.Name(id="min" | "max" as name), args=args, keywords=[]) if args:
                return (min if name == "min" else max)(map(value, args))
            case ast.Call(func=ast.Name(id="percent"), args=[a, b], keywords=[]):
                return value(a) * value(b) / 100
        raise BadSum(f"“{ast.unparse(node)}” is not allowed in a sum")

    return value(tree).quantize(Decimal("0.01"), ROUND_HALF_UP)


def shown(n: Decimal) -> str:
    return f"{n:f}".rstrip("0").rstrip(".") if "." in f"{n:f}" else f"{n:f}"
