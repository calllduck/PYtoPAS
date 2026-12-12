"""Translate a classroom subset of Python into Free Pascal source."""

import ast
from dataclasses import dataclass
import math
import re

MAX_SOURCE = 32_000
MIN_INTEGER = -(2**31)
MAX_INTEGER = 2**31 - 1
ATOM = 5

PASCAL_WORDS = set("""
    absolute abstract alias and array as asm assembler begin bitpacked boolean
    break case cdecl class const constructor continue cppdecl default destructor
    dispinterface div do downto dynamic else end except exit export exports
    external false far file finalization finally for forward function generic
    goto if implementation in index inherited initialization inline integer
    interface interrupt is label library local message mod name near nil nodefault
    nostackframe not object of oldfpccall on operator or otherwise out overload
    override packed pascal private procedure program property protected public
    published raise read real record register reintroduce repeat resourcestring
    result safecall sealed self set shl shr specialize static stdcall stored string
    system then threadvar to true try type unaligned unit until uses var virtual
    while with write writeln xor pybool pymodulo
""".split())

OPERATORS = {
    ast.Add: ("+", 3),
    ast.Sub: ("-", 3),
    ast.Mult: ("*", 4),
    ast.Div: ("/", 4),
    ast.Mod: ("MOD", 4),
}

COMPARISONS = {
    ast.Eq: "=", ast.NotEq: "<>", ast.Lt: "<",
    ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
}

NUMBER_TYPES = {"integer", "real"}

SIGNED_MODULO = """FUNCTION PyModulo(Dividend, Divisor: integer): integer;
BEGIN
  IF Divisor = -1 THEN
    EXIT(0);
  Result := Dividend MOD Divisor;
  IF (Result <> 0) AND ((Result < 0) <> (Divisor < 0)) THEN
    Result := Result + Divisor;
END;
"""

BOOLEAN_TEXT = """FUNCTION PyBool(Value: boolean): string;
BEGIN
  IF Value THEN
    EXIT('True');
  Result := 'False';
END;
"""


class TranspileError(ValueError):
    """An input diagnostic for the web editor."""


def fail(node, message):
    raise TranspileError(
        f"Line {node.lineno}, column {node.col_offset + 1}: {message}"
    )


def pascal_string(value, node):
    if len(value.encode("utf-8", errors="surrogatepass")) > 200:
        fail(node, "String literals are limited to 200 UTF-8 bytes.")
    parts = []
    letters = []
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            fail(node, "The string literal contains an invalid Unicode character.")
        if code < 32 or code >= 127:
            if letters:
                parts.append("'" + "".join(letters) + "'")
                letters.clear()
            parts.extend(f"#{byte}" for byte in char.encode("utf-8"))
        else:
            letters.append(char.replace("'", "''"))
    if letters:
        parts.append("'" + "".join(letters) + "'")
    return "".join(parts) or "''"


def integer_literal(node):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = node.operand
        if isinstance(operand, ast.Constant) and type(operand.value) is int:
            return -operand.value if isinstance(node.op, ast.USub) else operand.value
    return None


@dataclass(frozen=True)
class Expression:
    code: str
    kind: str
    precedence: int = ATOM

    def at(self, precedence):
        if self.precedence < precedence:
            return f"({self.code})"
        return self.code


class Generator:
    def __init__(self, source, filename):
        first_line = source.lstrip().splitlines()[0] if source.strip() else ""
        header = re.fullmatch(r"#\s*program\s+([A-Za-z][A-Za-z0-9_]*)\s*", first_line, re.I)
        stem = filename.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".py")
        self.used_names = set(PASCAL_WORDS)
        self.program = self.new_name(header[1] if header else stem, "Program").upper()
        self.names = {}
        self.types = {}
        self.defined = set()
        self.counters = {}
        self.signed_modulo = False
        self.boolean_text = False

    def new_name(self, original, prefix):
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", original)[:55]
        if not clean or not clean[0].isalpha() or clean.lower() in self.used_names:
            clean = f"{prefix}_{clean or 'main'}"
        candidate = clean
        suffix = 2
        while candidate.lower() in self.used_names:
            candidate = f"{clean}_{suffix}"
            suffix += 1
        self.used_names.add(candidate.lower())
        return candidate

    def bind(self, node, kind):
        name = node.id
        if name in {"print", "range"}:
            fail(node, f"The name {name} is reserved for a built-in function.")
        if name in self.counters:
            fail(node, "The loop variable cannot be reassigned inside the loop.")
        if name in self.types and self.types[name] != kind:
            fail(node, f"The type of {name} changed from {self.types[name]} to {kind}.")
        if name not in self.names:
            self.names[name] = self.new_name(name, "v")
            self.types[name] = kind
        self.defined.add(name)
        return self.names[name]

    def value(self, node):
        number = integer_literal(node)
        if number is not None:
            if not MIN_INTEGER <= number <= MAX_INTEGER:
                fail(node, "The integer is outside the signed 32-bit range.")
            return Expression(str(number), "integer", 3 if number < 0 else ATOM)
        if isinstance(node, ast.Constant):
            value = node.value
            if isinstance(value, bool):
                return Expression("True" if value else "False", "boolean")
            if isinstance(value, float) and math.isfinite(value):
                return Expression(repr(value).upper(), "real")
            if isinstance(value, str):
                return Expression(pascal_string(value, node), "string")
        if isinstance(node, ast.Name):
            if node.id not in self.defined:
                fail(node, f"The variable {node.id} is undefined at this point.")
            return Expression(self.names[node.id], self.types[node.id])
        if isinstance(node, ast.BinOp):
            return self.binary(node)
        if isinstance(node, ast.Compare):
            return self.compare(node)
        if isinstance(node, ast.UnaryOp):
            value = self.value(node.operand)
            if isinstance(node.op, ast.Not) and value.kind == "boolean":
                return Expression(f"NOT ({value.code})", "boolean")
            if isinstance(node.op, (ast.USub, ast.UAdd)) and value.kind in NUMBER_TYPES:
                operator = "-" if isinstance(node.op, ast.USub) else "+"
                return Expression(f"{operator}({value.code})", value.kind, 3)
        if isinstance(node, ast.BoolOp):
            items = [self.condition(item).code for item in node.values]
            operator = " AND " if isinstance(node.op, ast.And) else " OR "
            return Expression(operator.join(f"({item})" for item in items), "boolean", 1)
        fail(node, f"Unsupported expression: {type(node).__name__}.")

    def binary(self, node):
        if type(node.op) not in OPERATORS:
            fail(node, "This arithmetic operator is unsupported.")
        operator, strength = OPERATORS[type(node.op)]
        left, right = self.value(node.left), self.value(node.right)
        if operator == "+" and left.kind == right.kind == "string":
            return Expression(f"{left.at(strength)} + {right.at(strength + 1)}", "string", strength)
        if left.kind not in NUMBER_TYPES or right.kind not in NUMBER_TYPES:
            fail(node, f"The operator {operator} requires numeric operands.")
        if operator == "MOD":
            if left.kind != "integer" or right.kind != "integer":
                fail(node, "The % operator requires two integers.")
            divisor = integer_literal(node.right)
            dividend = integer_literal(node.left)
            nonnegative = (dividend is not None and dividend >= 0) or (
                isinstance(node.left, ast.Name) and self.counters.get(node.left.id, False)
            )
            if divisor == 0:
                fail(node, "The modulo divisor must be nonzero.")
            if divisor is None or divisor < 0 or not nonnegative:
                self.signed_modulo = True
                return Expression(f"PyModulo({left.code}, {right.code})", "integer")
        kind = "real" if "real" in (left.kind, right.kind) or operator == "/" else "integer"
        return Expression(f"{left.at(strength)} {operator} {right.at(strength + 1)}", kind, strength)

    def compare(self, node):
        if len(node.ops) != 1 or type(node.ops[0]) not in COMPARISONS:
            fail(node, "Use one comparison operator, such as > or !=.")
        left, right = self.value(node.left), self.value(node.comparators[0])
        both_numbers = left.kind in NUMBER_TYPES and right.kind in NUMBER_TYPES
        equality = isinstance(node.ops[0], (ast.Eq, ast.NotEq))
        if not both_numbers and not (equality and left.kind == right.kind):
            fail(node, "The comparison operands have incompatible types.")
        op = COMPARISONS[type(node.ops[0])]
        return Expression(f"{left.at(ATOM)} {op} {right.at(ATOM)}", "boolean", 2)

    def condition(self, node):
        value = self.value(node)
        if value.kind != "boolean":
            fail(node, "A condition requires a Boolean value or a comparison.")
        return value

    def output(self, call):
        options = {"sep": " ", "end": "\n"}
        used = set()
        for item in call.keywords:
            if item.arg not in options or item.arg in used:
                fail(item, "print() accepts sep and end as keyword arguments.")
            if not isinstance(item.value, ast.Constant) or not isinstance(item.value.value, str):
                fail(item, "The sep and end arguments must be string literals.")
            used.add(item.arg)
            options[item.arg] = item.value.value

        args = []
        for index, arg in enumerate(call.args):
            separator = options["sep"] if index + 1 < len(call.args) else ""
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                args.append(pascal_string(arg.value + separator, arg))
            else:
                value = self.value(arg)
                if value.kind == "boolean":
                    self.boolean_text = True
                    args.append(f"PyBool({value.code})")
                else:
                    args.append(value.code)
                if separator:
                    args.append(pascal_string(separator, call))
        ending = options["end"]
        if ending == "\n":
            return f"WRITELN({', '.join(args)});" if args else "WRITELN;"
        if ending or not args:
            args.append(pascal_string(ending, call))
        return f"WRITE({', '.join(args)});"

    def block(self, nodes, depth):
        lines = []
        for node in nodes:
            lines.extend(self.statement(node, depth))
        return lines

    def selection(self, node, pad, depth):
        condition = self.condition(node.test)
        before = self.defined.copy()
        yes = self.block(node.body, depth + 1)
        after_yes = self.defined
        self.defined = before
        start = [f"{pad}IF ({condition.code}) THEN", f"{pad}BEGIN", *yes]
        if not node.orelse:
            self.defined &= after_yes
            return [*start, f"{pad}END;"]
        no = self.block(node.orelse, depth + 1)
        self.defined &= after_yes
        return [*start, f"{pad}END", f"{pad}ELSE", f"{pad}BEGIN", *no, f"{pad}END;"]

    def loop(self, node, pad, depth):
        call = node.iter
        if (
            not isinstance(node.target, ast.Name) or not isinstance(call, ast.Call)
            or not isinstance(call.func, ast.Name) or call.func.id != "range"
            or call.keywords or not 1 <= len(call.args) <= 2 or node.orelse
        ):
            fail(node, "Use for name in range(stop) or for name in range(start, stop).")
        start_node = call.args[0] if len(call.args) == 2 else None
        stop_node = call.args[-1]
        start = self.value(start_node) if start_node is not None else Expression("0", "integer")
        stop = self.value(stop_node)
        if start.kind != "integer" or stop.kind != "integer":
            fail(call, "The range() bounds must be integers.")
        stop_value = integer_literal(stop_node)
        if stop_value == MIN_INTEGER:
            fail(stop_node, "The range() stop value is too small to translate.")
        upper = str(stop_value - 1) if stop_value is not None else f"{stop.at(3)} - 1"

        before = self.defined.copy()
        counter = self.bind(node.target, "integer")
        name = node.target.id
        start_value = integer_literal(start_node) if start_node is not None else 0
        self.counters[name] = start_value is not None and start_value >= 0
        body = self.block(node.body, depth + 1)
        del self.counters[name]
        self.defined = before - {name}
        return [
            f"{pad}FOR {counter} := {start.code} TO {upper} DO",
            f"{pad}BEGIN", *body, f"{pad}END;",
        ]

    def statement(self, node, depth):
        pad = "  " * depth
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                value = self.value(node.value)
                name = self.bind(target, value.kind)
                return [f"{pad}{name} := {value.code};"]
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if isinstance(call.func, ast.Name) and call.func.id == "print":
                return [pad + self.output(call)]
        if isinstance(node, ast.If):
            return self.selection(node, pad, depth)
        if isinstance(node, ast.For):
            return self.loop(node, pad, depth)
        if isinstance(node, ast.Pass):
            return []
        fail(node, f"Unsupported statement: {type(node).__name__}.")

    def generate(self, tree):
        body = self.block(tree.body, 1)
        lines = [f"PROGRAM {self.program};", "{$MODE OBJFPC}{$H+}{$CODEPAGE UTF8}{$R+}{$Q+}"]
        if self.types:
            groups = {}
            for name, kind in self.types.items():
                groups.setdefault(kind, []).append(self.names[name])
            lines.append("VAR")
            for kind, names in groups.items():
                lines.append(f"  {', '.join(names)}: {kind};")
        if self.signed_modulo:
            lines.extend(SIGNED_MODULO.rstrip().splitlines())
        if self.boolean_text:
            lines.extend(BOOLEAN_TEXT.rstrip().splitlines())
        lines.extend(["BEGIN", *body, "END."])
        return "\n".join(lines) + "\n"


def transpile(source: str, filename: str = "main.py") -> str:
    """Turn source text into Pascal without evaluating the input."""
    if not source.strip():
        raise TranspileError("Enter Python code first.")
    if len(source) > MAX_SOURCE:
        raise TranspileError("Python source is limited to 32,000 characters.")
    try:
        tree = ast.parse(source, filename=filename)
        return Generator(source, filename).generate(tree)
    except SyntaxError as error:
        raise TranspileError(
            f"Python syntax error at line {error.lineno}, column {error.offset}: {error.msg}"
        ) from None
    except (RecursionError, UnicodeEncodeError):
        raise TranspileError("Could not process the Python source structure or text.") from None
