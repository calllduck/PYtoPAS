"""Run the supported Python and generated Pascal programs independently."""

import ast
import math
import operator
import re
import time

from transpiler import MAX_INTEGER, MIN_INTEGER, transpile


MAX_OUTPUT = 24_000
MAX_ITERATIONS = 50_000
MAX_SECONDS = 2
MAX_INTEGER_BITS = 4096

ARITHMETIC = {
    ast.Add: ("+", operator.add),
    ast.Sub: ("-", operator.sub),
    ast.Mult: ("*", operator.mul),
    ast.Div: ("/", operator.truediv),
    ast.Mod: ("mod", operator.mod),
}
OPERATIONS = dict(ARITHMETIC.values())
COMPARISONS = {
    "=": ast.Eq,
    "<>": ast.NotEq,
    "<": ast.Lt,
    "<=": ast.LtE,
    ">": ast.Gt,
    ">=": ast.GtE,
}
PRECEDENCE = {
    **dict.fromkeys(COMPARISONS, 1),
    "+": 2,
    "-": 2,
    "or": 2,
    "*": 3,
    "/": 3,
    "mod": 3,
    "and": 3,
}
DEFAULTS = {"integer": 0, "real": 0.0, "string": "", "boolean": False}
HELPERS = {"pybool", "pymodulo"}
TOKEN = re.compile(
    r"(?P<skip>\s+|\{\$[^}]*\})"
    r"|(?P<string>(?:'(?:''|[^'])*'|#[0-9]+)+)"
    r"|(?P<number>[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?)"
    r"|(?P<word>[A-Za-z][A-Za-z0-9_]*)"
    r"|(?P<symbol>:=|<>|<=|>=|[().,;:+*/=<>\-])"
)
STRING_PART = re.compile(r"'((?:''|[^'])*)'|#([0-9]+)")


class RunError(ValueError):
    """A diagnostic that can be shown with program output."""


def call(name, *arguments):
    return ast.Call(ast.Name(name, ast.Load()), list(arguments), [])


def variable(name, context):
    # Pascal identifiers are case-insensitive and may be Python keywords.
    return ast.Name("pas_" + name, context)


def assignment(name, value):
    return ast.Assign([variable(name, ast.Store())], value)


def checked_integer(value):
    if type(value) is not int or not MIN_INTEGER <= value <= MAX_INTEGER:
        raise RunError("The Pascal value is outside the signed 32-bit integer range.")
    return value


def checked_value(kind, value):
    if kind == "integer":
        return checked_integer(value)
    if kind == "real":
        value = float(value)
        if not math.isfinite(value):
            raise RunError("The Pascal real value is outside the supported range.")
    return value


def pascal_number(value):
    if not math.isfinite(value):
        raise RunError("The Pascal real value is outside the supported range.")
    mantissa, exponent = f"{value: .16E}".split("E")
    return f"{mantissa}E{int(exponent):+04d}"


class Execution:
    def __init__(self):
        self.deadline = time.monotonic() + MAX_SECONDS
        self.iterations = 0
        self.length = 0
        self.output = []
        self.normalized = []

    def check_time(self):
        if time.monotonic() > self.deadline:
            raise RunError("Execution timed out.")

    def loop(self, start, stop):
        for value in range(start, stop):
            self.iterations += 1
            if self.iterations > MAX_ITERATIONS:
                raise RunError("Execution reached the 50,000-iteration limit.")
            self.check_time()
            yield value

    def python_range(self, start, stop=None):
        return self.loop(0, start) if stop is None else self.loop(start, stop)

    def pascal_range(self, start, stop):
        return self.loop(checked_integer(start), checked_integer(stop) + 1)

    def calculate(self, operation, left, right):
        self.check_time()
        if operation == "pascal_mod":
            remainder = abs(left) % abs(right)
            return -remainder if left < 0 else remainder
        value = OPERATIONS[operation](left, right)
        if isinstance(value, str) and len(value) > MAX_OUTPUT:
            raise RunError("The string exceeds the execution length limit.")
        if type(value) is int and value.bit_length() > MAX_INTEGER_BITS:
            raise RunError("The integer exceeds the execution size limit.")
        return value

    def emit(self, text, normalized):
        self.check_time()
        self.length += len(text)
        if self.length > MAX_OUTPUT:
            raise RunError("Output exceeds 24,000 characters.")
        self.output.append(text)
        self.normalized.append(normalized)

    def python_print(self, *values, sep=" ", end="\n"):
        for index, value in enumerate(values):
            if index:
                self.emit(sep, sep)
            text = str(value)
            self.emit(text, text)
        self.emit(end, end)

    def pascal_write(self, newline, *values):
        for value in values:
            normalized = str(value)
            text = pascal_number(value) if type(value) is float else normalized
            self.emit(text, normalized)
        if newline:
            self.emit("\n", "\n")

    def result(self, error):
        return {"output": "".join(self.output), "error": error}


class LimitPythonOperations(ast.NodeTransformer):
    def visit_BinOp(self, node):
        self.generic_visit(node)
        operation, _ = ARITHMETIC[type(node.op)]
        return ast.copy_location(call("$calculate", ast.Constant(operation), node.left, node.right), node)


def python_tree(source, filename):
    # Validate with the same subset as the transpiler before running user code.
    transpile(source, filename)
    return LimitPythonOperations().visit(ast.parse(source, filename=filename))


def tokenize(source):
    offset = 0
    while offset < len(source):
        match = TOKEN.match(source, offset)
        if not match:
            line = source.count("\n", 0, offset) + 1
            raise RunError(f"Unrecognized Pascal token on line {line}.")
        if match.lastgroup != "skip":
            token = match.group()
            yield match.lastgroup, token if match.lastgroup == "string" else token.lower()
        offset = match.end()
    yield "end", ""


def string_value(text):
    data = bytearray()
    for literal, byte in STRING_PART.findall(text):
        if byte:
            data.append(int(byte))
        else:
            data.extend(literal.replace("''", "'").encode("utf-8"))
    return data.decode("utf-8")


class PascalParser:
    """Parse the Pascal emitted by PYtoPAS into executable syntax nodes."""

    def __init__(self, source):
        self.tokens = iter(tokenize(source))
        self.kind, self.token = next(self.tokens)
        self.variables = {}

    def take(self):
        if self.kind == "end":
            raise RunError("Unexpected end of Pascal source.")
        token = self.token
        self.kind, self.token = next(self.tokens)
        return token

    def accept(self, token):
        if self.token != token:
            return False
        self.take()
        return True

    def expect(self, token):
        if not self.accept(token):
            raise RunError(f"Expected Pascal token {token}.")

    def identifier(self):
        if self.kind != "word":
            raise RunError("Expected a Pascal variable or program name.")
        return self.take()

    def declaration(self):
        names = [self.identifier()]
        while self.accept(","):
            names.append(self.identifier())
        self.expect(":")
        kind = self.identifier()
        if kind not in DEFAULTS:
            raise RunError(f"Unsupported Pascal type: {kind}.")
        return dict.fromkeys(names, kind)

    def parse(self):
        self.expect("program")
        self.identifier()
        self.expect(";")
        if self.accept("var"):
            while self.token not in ("function", "begin"):
                self.variables.update(self.declaration())
                self.expect(";")
        body = [
            assignment(name, ast.Constant(DEFAULTS[kind]))
            for name, kind in self.variables.items()
        ]
        while self.accept("function"):
            body.append(self.function())
        body.extend(self.block())
        self.expect(".")
        if self.kind != "end":
            raise RunError("Unexpected code after the final END. in the Pascal program.")
        return ast.Module(body, [])

    def function(self):
        name = self.identifier()
        if name not in HELPERS:
            raise RunError(f"Unsupported Pascal function: {name}.")
        self.expect("(")
        parameters = self.declaration()
        self.expect(")")
        self.expect(":")
        kind = self.identifier()
        if kind not in DEFAULTS:
            raise RunError(f"Unsupported Pascal type: {kind}.")
        self.expect(";")
        globals_ = self.variables
        self.variables = {**globals_, **parameters, "result": kind}
        body = [assignment("result", ast.Constant(DEFAULTS[kind]))]
        body.extend(self.block())
        body.append(ast.Return(variable("result", ast.Load())))
        self.variables = globals_
        self.expect(";")
        arguments = ast.arguments(
            posonlyargs=[], args=[ast.arg(variable(name, ast.Load()).id) for name in parameters],
            vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
        )
        return ast.FunctionDef(
            name=variable(name, ast.Load()).id, args=arguments, body=body,
            decorator_list=[], returns=None, type_comment=None, type_params=[],
        )

    def block(self):
        self.expect("begin")
        body = []
        while not self.accept("end"):
            body.append(self.statement())
            if self.token != "end":
                self.expect(";")
        return body or [ast.Pass()]

    def statement(self):
        if self.accept("if"):
            condition = self.expression()
            self.expect("then")
            yes = [self.statement()]
            no = [self.statement()] if self.accept("else") else []
            return ast.If(condition, yes, no)
        if self.accept("for"):
            name = self.identifier()
            self.expect(":=")
            start = self.expression()
            self.expect("to")
            stop = self.expression()
            self.expect("do")
            return ast.For(variable(name, ast.Store()), call("$range", start, stop), [self.statement()], [])
        if self.token == "begin":
            # A neutral Python block preserves this Pascal statement's scope.
            return ast.If(ast.Constant(True), self.block(), [])
        if self.token in ("write", "writeln"):
            newline = self.take() == "writeln"
            values = self.arguments() if self.token == "(" else []
            return ast.Expr(call("$write", ast.Constant(newline), *values))
        if self.accept("exit"):
            self.expect("(")
            value = self.expression()
            self.expect(")")
            return ast.Return(value)
        name = self.identifier()
        kind = self.variables.get(name)
        if not kind:
            raise RunError(f"Undeclared Pascal variable: {name}.")
        self.expect(":=")
        return assignment(name, call("$assign", ast.Constant(kind), self.expression()))

    def arguments(self):
        self.expect("(")
        if self.accept(")"):
            return []
        arguments = [self.expression()]
        while self.accept(","):
            arguments.append(self.expression())
        self.expect(")")
        return arguments

    def expression(self, minimum=1):
        left = self.atom()
        while PRECEDENCE.get(self.token, 0) >= minimum:
            operation = self.take()
            right = self.expression(PRECEDENCE[operation] + 1)
            if operation in COMPARISONS:
                left = ast.Compare(left, [COMPARISONS[operation]()], [right])
            elif operation in ("and", "or"):
                left = ast.BoolOp(ast.And() if operation == "and" else ast.Or(), [left, right])
            else:
                name = "pascal_mod" if operation == "mod" else operation
                left = call("$calculate", ast.Constant(name), left, right)
        return left

    def atom(self):
        unary = {"+": ast.UAdd, "-": ast.USub, "not": ast.Not}.get(self.token)
        if unary:
            self.take()
            return ast.UnaryOp(unary(), self.atom())
        if self.accept("("):
            value = self.expression()
            self.expect(")")
            return value
        if self.kind == "string":
            return ast.Constant(string_value(self.take()))
        if self.kind == "number":
            token = self.take()
            return ast.Constant(float(token) if "." in token or "e" in token else int(token))
        if self.token in ("true", "false"):
            return ast.Constant(self.take() == "true")
        name = self.identifier()
        if self.token == "(" and name in HELPERS:
            return call(variable(name, ast.Load()).id, *self.arguments())
        return variable(name, ast.Load())


def execute(execution, make_tree, filename, builtins):
    error = None
    try:
        program = compile(ast.fix_missing_locations(make_tree()), filename, "exec")
        exec(program, {"__builtins__": builtins, "__name__": "__program__"})
    except ZeroDivisionError:
        error = "Division or modulo by zero."
    except (ArithmeticError, ValueError, SyntaxError, NameError, TypeError) as exception:
        error = str(exception)
    except RecursionError:
        error = "The code is nested too deeply to run."
    return execution.result(error)


def compare_programs(source, pascal, filename):
    python = Execution()
    python_result = execute(python, lambda: python_tree(source, filename), filename, {
        "print": python.python_print,
        "range": python.python_range,
        "$calculate": python.calculate,
    })
    pascal_run = Execution()
    pascal_result = execute(pascal_run, lambda: PascalParser(pascal).parse(), "program.pas", {
        "$calculate": pascal_run.calculate,
        "$assign": checked_value,
        "$range": pascal_run.pascal_range,
        "$write": pascal_run.pascal_write,
    })
    if python_result["error"] or pascal_result["error"]:
        comparison = "error"
    elif python_result["output"] == pascal_result["output"]:
        comparison = "equal"
    elif python_result["output"] == "".join(pascal_run.normalized):
        comparison = "equivalent"
    else:
        comparison = "different"
    return {"python": python_result, "pascal": pascal_result, "comparison": comparison}
