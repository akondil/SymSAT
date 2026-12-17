"""Shared expression parsing/conversion for the SymSAT revision study.
Tree format: ('num', text) | ('var', name) | ('op', op, a, b) | ('neg', a) | ('call', name, [args]).
Numeric literals of the form integer/integer are one leaf; this is the common AST convention.
"""
import re
import sympy as sp

TOKEN_RE = re.compile(r"\d+|[A-Za-z_][A-Za-z0-9_]*|\*\*|[+\-*/^(),]")
FUNCS = {"sin", "cos", "exp", "ln", "log", "sqrt", "Abs"}


class Parser:
    def __init__(self, text):
        self.toks = TOKEN_RE.findall(text)
        self.i = 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self):
        t = self.peek()
        if t is None:
            raise ValueError("unexpected end")
        self.i += 1
        return t

    def parse(self):
        t = self.expr()
        if self.i != len(self.toks):
            raise ValueError("trailing tokens: %r" % self.toks[self.i:])
        return t

    def expr(self):
        t = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()
            t = ("op", op, t, self.term())
        return t

    def term(self):
        t = self.factor()
        while self.peek() in ("*", "/"):
            op = self.take()
            t = ("op", op, t, self.factor())
        return t

    def factor(self):
        if self.peek() == "+":
            self.take()
            return self.factor()
        if self.peek() == "-":
            self.take()
            return ("neg", self.factor())
        return self.power()

    def power(self):
        base = self.primary()
        if self.peek() in ("^", "**"):
            self.take()
            exp = self.factor()
            return ("op", "^", base, exp)
        return base

    def primary(self):
        t = self.take()
        if t == "(":
            v = self.expr()
            if self.take() != ")":
                raise ValueError("missing )")
            return v
        if t[0].isdigit():
            # integer or rational literal
            if self.peek() == "/" and self.i + 1 < len(self.toks) and self.toks[self.i + 1][0].isdigit():
                self.take()
                d = self.take()
                return ("num", t + "/" + d)
            return ("num", t)
        if t[0].isalpha() or t[0] == "_":
            if self.peek() == "(":
                self.take()
                args = []
                if self.peek() != ")":
                    args.append(self.expr())
                    while self.peek() == ",":
                        self.take()
                        args.append(self.expr())
                if self.take() != ")":
                    raise ValueError("missing )")
                if t not in FUNCS:
                    raise ValueError("unknown function " + t)
                return ("call", t, args)
            return ("var", t)
        raise ValueError("unexpected token %r" % t)


def parse(text):
    return Parser(text).parse()


def nodes(t):
    k = t[0]
    if k in ("num", "var"):
        return 1
    if k == "neg":
        return 1 + nodes(t[1])
    if k == "call":
        return 1 + sum(nodes(a) for a in t[2])
    return 1 + nodes(t[2]) + nodes(t[3])


def to_sexpr(t):
    k = t[0]
    if k == "num":
        return t[1]
    if k == "var":
        return t[1]
    if k == "neg":
        return "(neg %s)" % to_sexpr(t[1])
    if k == "call":
        return "(" + t[1] + " " + " ".join(to_sexpr(a) for a in t[2]) + ")"
    return "(%s %s %s)" % (t[1], to_sexpr(t[2]), to_sexpr(t[3]))


SX_TOKEN = re.compile(r"\(|\)|[^\s()]+")


def parse_sexpr(text):
    toks = SX_TOKEN.findall(text)
    pos = [0]

    def rd():
        tok = toks[pos[0]]
        pos[0] += 1
        if tok == "(":
            head = toks[pos[0]]
            pos[0] += 1
            args = []
            while toks[pos[0]] != ")":
                args.append(rd())
            pos[0] += 1
            if head in ("+", "-", "*", "/", "^"):
                # - is binary in this language; unary minus is neg
                return ("op", head, args[0], args[1])
            if head == "neg":
                return ("neg", args[0])
            return ("call", head, args)
        if re.fullmatch(r"\d+(/\d+)?", tok):
            return ("num", tok)
        return ("var", tok)

    v = rd()
    if pos[0] != len(toks):
        raise ValueError("trailing sexpr tokens")
    return v


def to_sympy(t):
    k = t[0]
    if k == "num":
        if "/" in t[1]:
            a, b = t[1].split("/")
            return sp.Rational(int(a), int(b))
        return sp.Integer(int(t[1]))
    if k == "var":
        return sp.Symbol(t[1], real=True)
    if k == "neg":
        return -to_sympy(t[1])
    if k == "call":
        name = t[1]
        args = [to_sympy(a) for a in t[2]]
        fn = {"sin": sp.sin, "cos": sp.cos, "exp": sp.exp, "ln": sp.log,
              "log": sp.log, "sqrt": sp.sqrt, "Abs": sp.Abs}[name]
        return fn(*args)
    op = t[1]
    a = to_sympy(t[2])
    b = to_sympy(t[3])
    if op == "+": return a + b
    if op == "-": return a - b
    if op == "*": return a * b
    if op == "/": return a / b
    if op == "^": return a ** b
    raise ValueError(op)
