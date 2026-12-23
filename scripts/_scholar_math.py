"""Paragraphs and checked $...$ formulas for manuscripts, with numbers bound to the registered design."""

from fractions import Fraction
import html
from html.entities import codepoint2name
import re
import unicodedata

TOKEN = re.compile(r"\{\{([a-z][a-z0-9_]{0,39})\}\}")
MAX_LENGTH = 600
MAX_DEPTH = 12
STRUCTURAL = {"0", "1", "2"}


def words(text):
    return frozenset(text.split())


GREEK = words("""alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi rho
    varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi
    Omega ell hbar""")
FUNCTIONS = words("""ln log exp sin cos tan cot sec csc sinh cosh tanh arcsin arccos arctan max min sup inf lim det
    dim deg gcd arg ker Pr sum prod int iint oint bigcup bigcap""")
OPERATORS = words("""cdot times div pm mp ast circ oplus otimes cup cap setminus wedge vee partial nabla forall exists
    langle lfloor lceil lvert lVert""")
EQUALITIES = words("approx equiv sim simeq cong propto")
ARROWS = words("to rightarrow mapsto")
IMPLICATIONS = words("Rightarrow implies Leftrightarrow iff")
INEQUALITIES = words("le leq ge geq ll gg ne neq notin subset subseteq perp parallel mid")
CLOSERS = words("rangle rfloor rceil rvert rVert")
SYMBOLS = words("infty emptyset ldots cdots dots prime")
SPACES = words("quad qquad , ; : !")
ACCENTS = words("sqrt hat bar tilde vec dot ddot overline underline widehat widetilde")
FONTS = words("mathbf mathbb mathcal mathrm mathit boldsymbol text operatorname")
FRACTIONS = words("frac dfrac tfrac binom")
DELIMITERS = words("( ) [ ] | . { } langle rangle lfloor rfloor lceil rceil lvert rvert lVert rVert")
LEXER = re.compile(r"\\[A-Za-z]+|\\.|\d+(?:\.\d+)?|[A-Za-z]|\s+|.", re.S)


class FormulaError(ValueError):
    """Explains a rejected formula to the writing model."""


class Item:
    """One typeset unit with a compact form for comparison against the design."""

    def __init__(self, kind, text, *, digit=False, variable=False):
        self.kind, self.text, self.digit, self.variable = kind, text, digit, variable


class Parser:
    def __init__(self, source, registry):
        self.tokens = [t for t in LEXER.findall(source) if not t.isspace()]
        self.index = 0
        self.registry = registry

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else ""

    def take(self):
        token = self.peek()
        if not token:
            raise FormulaError("it ends too early")
        self.index += 1
        return token

    def number(self, token):
        if token not in self.registry["numbers"] and token not in STRUCTURAL:
            raise FormulaError(f"the number {token} is not in the registered design")
        return Item("number", token, digit=True)

    def argument(self, depth, *, script=False):
        """Read a braced group or one symbol, never the first digit of a longer number."""
        token = self.take()
        if token == "{":
            items = self.row(depth + 1, "}", script=script)
            if not items:
                raise FormulaError("it has an empty group")
            compact = "".join(i.text for i in items)
            return Item("symbol", compact, digit=any(i.digit for i in items), variable=any(i.variable for i in items))
        if re.fullmatch(r"[A-Za-z]", token):
            return Item("symbol", token, variable=True)
        if re.fullmatch(r"\d", token):
            return self.number(token)
        name = token[1:]
        if token[0] == "\\" and name in GREEK | SYMBOLS:
            return Item("symbol", name, variable=name in GREEK)
        if script and token in ("*", "+", "-"):
            return Item("symbol", token)
        raise FormulaError("command arguments, subscripts and superscripts need braces")

    def label(self, name):
        if self.take() != "{":
            raise FormulaError(f"\\{name} needs braces")
        text = ""
        while (token := self.take()) != "}":
            if not re.fullmatch(r"[A-Za-z-]", token):
                raise FormulaError(f"\\{name} only accepts letters")
            text += token
        if not text:
            raise FormulaError("it has an empty group")
        # Upright words may be units, so they never turn a number into a symbolic expression.
        return Item("symbol", text, variable=name not in ("mathrm", "text", "operatorname"))

    def command(self, name, depth, sizes):
        if name in GREEK:
            return Item("symbol", name, variable=True)
        if name in FUNCTIONS:
            return Item("function", name)
        if name in OPERATORS:
            return Item("operator", "*" if name in ("cdot", "times") else name)
        if name in EQUALITIES:
            return Item("equality", name)
        if name in ARROWS:
            return Item("arrow", name)
        if name in IMPLICATIONS:
            return Item("comma", name)
        if name in INEQUALITIES:
            return Item("inequality", name)
        if name == "in":
            return Item("membership", name)
        if name in SYMBOLS | CLOSERS:
            return Item("symbol", name)
        if name in SPACES:
            return Item("space", "")
        if name in "{}|":
            return Item("symbol" if name == "}" else "operator", "\\" + name if name != "|" else name)
        if name in ACCENTS:
            inner = self.argument(depth)
            return Item("symbol", f"{name}({inner.text})", digit=inner.digit, variable=inner.variable)
        if name in FONTS:
            return self.label(name)
        if name in FRACTIONS:
            top, bottom = self.argument(depth), self.argument(depth)
            simple = name != "binom" and all(re.fullmatch(r"\d+(?:\.\d+)?", i.text) for i in (top, bottom))
            text = f"{top.text}/{bottom.text}" if simple else f"{name.lstrip('dt')}({top.text})({bottom.text})"
            return Item("symbol", text, digit=top.digit or bottom.digit, variable=top.variable or bottom.variable)
        if name in ("left", "right"):
            token = self.take()
            if token.lstrip("\\") not in DELIMITERS or token in ("{", "}"):
                raise FormulaError(f"\\{name} needs a delimiter")
            if name == "right":
                if not sizes:
                    raise FormulaError("\\left and \\right do not match")
                sizes.pop()
                return Item("symbol", "" if token == "." else token)
            sizes.append(token)
            return Item("operator", "" if token == "." else token)
        raise FormulaError(f"\\{name} is not an allowed command")

    def row(self, depth, closing="", *, script=False):
        if depth > MAX_DEPTH:
            raise FormulaError("it is nested too deeply")
        items, sizes, scripts = [], [], set()
        while self.peek() != closing:
            token = self.take()
            last = next((i for i in reversed(items) if i.kind != "space"), None)
            if token in ("^", "_"):
                if (last is None or token in scripts
                        or last.kind not in ("symbol", "function", "number") and last.text != "|"):
                    raise FormulaError("a subscript or superscript has no single base")
                scripts.add(token)
                inner = self.argument(depth, script=True)
                last.text += token + inner.text
                if token == "^":
                    last.digit |= inner.digit
                    last.variable |= inner.variable
                continue
            if token == "'":
                if last is None or last.kind not in ("symbol", "function") or "^" in scripts:
                    raise FormulaError("a prime has no base")
                last.text += token
                continue
            if token[0].isdigit():
                # Juxtaposed digits, groups or symbols could spell out an unregistered value.
                if last is not None and last.kind in ("number", "symbol"):
                    raise FormulaError("a number must come first or follow an operator")
                item = self.number(token)
            elif re.fullmatch(r"[A-Za-z]", token):
                item = Item("symbol", token, variable=True)
            elif token[0] == "\\" and len(token) > 1:
                item = self.command(token[1:], depth, sizes)
            elif token in "+-*/([|":
                item = Item("operator", token)
            elif token in ")]!":
                item = Item("symbol", token)
            elif token in "=:":
                item = Item("equality" if token == "=" else "space", token if token == "=" else "")
            elif token in "<>":
                item = Item("inequality", token)
            elif token == ",":
                item = Item("comma", token)
            elif token == "." and not depth and not self.peek() and items:
                break
            else:
                raise FormulaError(f"the character {token!r} is not allowed here")
            if item.kind != "space":
                scripts = set()
            items.append(item)
        if closing:
            self.take()
        if sizes:
            raise FormulaError("\\left and \\right do not match")
        self.relations(items, script, nested=depth > 0)
        return items

    def folded(self, items):
        """Check each parenthesized part on its own and join it into one unit."""
        stack = [[]]
        for item in items:
            if item.kind == "space":
                continue
            if item.text in ("(", "["):
                stack.append([item])
            elif item.text[:1] in (")", "]"):
                if len(stack) == 1:
                    raise FormulaError("its parentheses do not match")
                inner = stack.pop()
                self.relations(inner[1:], False, nested=True)
                inner.append(item)
                stack[-1].append(Item("symbol", "".join(i.text for i in inner), digit=any(i.digit for i in inner),
                                      variable=any(i.variable for i in inner)))
            else:
                stack[-1].append(item)
        if len(stack) > 1:
            raise FormulaError("its parentheses do not match")
        return stack[0]

    def relations(self, items, script, *, nested):
        """Accept a symbol equal to a bare number only as registered in the design."""
        pieces, separators = [[]], [None]
        for item in self.folded(items):
            if item.kind in ("equality", "inequality", "arrow", "membership", "comma"):
                separators.append(item.kind)
                pieces.append([])
            else:
                pieces[-1].append(item)
        separators.append(None)
        names, values, relation, exact = set(), set(), None, False
        for index, piece in enumerate(pieces):
            before, after = separators[index:index + 2]
            related, listed = before not in (None, "comma"), after in (None, "comma")
            text = "".join(i.text for i in piece)
            # A coefficient before plain letters, such as 0.8 s, reads like a value with a unit.
            coefficient = re.fullmatch(r"-?(\d+(?:\.\d+)?)\*?[A-Za-z]{1,3}", text)
            quantity = coefficient and coefficient[1] not in STRUCTURAL and len(piece[-1].text) == 1
            numeric = quantity or any(i.digit for i in piece) and not any(i.variable for i in piece)
            if not related and not listed:
                names, values, relation = set(), set(), None
            elif related:
                relation = before
                # An interval bounds a symbol, while a finite set fixes its values.
                exact = relation in ("equality", "arrow") or relation == "membership" and text.startswith("\\{")
                if not exact:
                    names, values = set(), set()
            elif relation is None and numeric and not nested:
                raise FormulaError(f"the number {text} stands without a symbol")
            text = text.replace("\\{", "").replace("\\}", "")
            if relation and exact:
                structural = script or relation == "arrow"
                if numeric:
                    self.bound(names, {text}, structural)
                elif related:
                    self.bound({text}, values, structural)
            if text:
                (values if numeric else names).add(text)

    def bound(self, names, values, structural):
        for value in values:
            if structural and value in STRUCTURAL:
                continue
            if not any(value in self.registry["values"].get(name, ()) for name in names):
                symbol = min(names, default="a number")
                raise FormulaError(f"{symbol}={value} is not registered in the design")


def _identifier(text):
    text = "".join(codepoint2name.get(ord(c), c) if ord(c) > 127 else c for c in text)
    return re.sub(r"[\\{}\s]", "", text)


def _value(text):
    text = re.sub(r"\s", "", text).replace("−", "-").replace("×", "*").lower()
    text = re.sub(r"e([+-]?)0*(\d+)$", lambda m: "*10^" + ("-" if m[1] == "-" else "") + m[2], text)
    return re.sub(r"^(-?)1\*", r"\1", text)


NUMBER = r"\d+(?:\.\d+)?"
QUANTITY = rf"[-−]?\s*{NUMBER}(?:[eE][+-]?\d+|\s*[×*]\s*10\^[-−]?\d+|\^[-−]?\d+|\s*/\s*{NUMBER})?"
# An operator or a variable after the number means that it is only part of an expression.
QUANTITY += r"(?!\.?\w|\s*[-+−·/^*×(\\]|\s*[A-Za-z](?![A-Za-z]))"
ASSIGNMENT = re.compile(
    r"(?<![\w\\.)}^])(\\?[A-Za-z]+|[Α-ω])((?:_(?:\{\w+\}|\w+))?'*(?:\([^()=<>]{0,40}\))?)"
    rf"\s*(?:=|∈|≈)\s*[\[{{]?\s*({QUANTITY}(?:\s*,?\s*(?:and\s+)?{QUANTITY})*)")


def _rational(text):
    """Evaluate a design constant exactly, with bounded exponents on model input."""
    match = re.fullmatch(rf"(-?)(?:({NUMBER})([/*]))?({NUMBER})(?:\^(-?\d{{1,3}}))?", text)
    if not match or len(text) > MAX_LENGTH:
        return None
    sign, factor, op, base, exponent = match.groups()
    value = Fraction(base)
    if exponent is not None:
        if not value and int(exponent) <= 0:
            return None
        value **= int(exponent)
    if op == "/":
        if not value:
            return None
        value = Fraction(factor) / value
    elif op == "*":  # Scientific notation in the registry.
        value *= Fraction(factor)
    return -value if sign else value


def _standalone(source, known):
    """Recognize only a complete literal, fraction or power, never a piece of an equation."""
    text = source.strip()
    frac = re.fullmatch(rf"(-?)\\[dt]?frac\s*\{{\s*({NUMBER})\s*\}}\s*\{{\s*(.+?)\s*\}}", text)
    if frac:
        text = f"{frac[1]}{frac[2]}/{frac[3]}"
    match = re.fullmatch(rf"(-?(?:{NUMBER}\s*/\s*)?{NUMBER})(?:\s*\^\s*(?:\{{(-?\d{{1,3}})\}}|(\d)))?", text)
    if not match:
        return False
    literal, power, digit = match.groups()
    text = re.sub(r"\s", "", literal)
    # A quotient such as 7.82/7.82 must not smuggle in an unregistered measurement.
    if "/" in text and not set(text.lstrip("-").split("/")) <= known["numbers"] | STRUCTURAL:
        return False
    if power or digit:
        if int(power or digit) == 0 or Fraction(text.split("/")[-1]) in (0, 1, -1):
            return False
        text += "^" + (power or digit)
    return _rational(text) in known["constants"]


def _plain_scripts(text):
    """Write Unicode superscripts and subscripts of the design with ASCII markers."""
    def convert(match):
        plain = unicodedata.normalize("NFKC", match[0]).replace("−", "-")
        return ("^" if "SUPERSCRIPT" in unicodedata.name(match[0][0]) else "_") + plain
    return re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+|[₀-₉]+", convert, text)


def registry(plan, *, legacy=False):
    """Collect the numbers and symbol=value definitions fixed before any experiment ran."""
    numbers, values = set(), {}
    fields = [plan[k] for k in ("hypothesis", "alternative", "method", "decision_rule")]
    for field in fields:
        text = _plain_scripts(field)
        # Identifiers such as S2 or binary64 do not register a number.
        for match in re.finditer(rf"(?<![A-Za-z\d.])({NUMBER})(?:[eE][+-]?0*(\d+))?", text):
            numbers.add(match[1])
            if match[2]:
                numbers.update(("10", match[2]))
        for match in ASSIGNMENT.finditer(text):
            # In a+f(0)=0 the final term alone has no registered value.
            if text[:match.start()].rstrip()[-1:] in tuple("+-−*/×·|"):
                continue
            found = re.findall(QUANTITY, match[3])
            values.setdefault(_identifier(match[1] + match[2]), set()).update(_value(v) for v in found)
    constants = set() if legacy else {_rational(v) for group in values.values() for v in group}
    constants.discard(None)
    return {"numbers": numbers, "values": values, "constants": constants}


def describe(plan):
    """The same registry in a stable form for the writing requests."""
    found = registry(plan)
    return {"numbers": sorted(found["numbers"] | STRUCTURAL, key=float),
            "values": {k: sorted(v) for k, v in sorted(found["values"].items())}}


def check_formula(source, known):
    if not source.strip():
        raise FormulaError("it is empty. Use single dollar signs, never a double pair")
    if len(source) > MAX_LENGTH:
        raise FormulaError(f"it exceeds {MAX_LENGTH} characters")
    if not source.isascii() or re.search(r"\n\s*\n|[^\x20-\x7e\s]", source):
        raise FormulaError("only ASCII LaTeX within one paragraph is allowed")
    if known["constants"] and _standalone(source, known):
        return
    items = Parser(source, known).row(0)
    if any(i.digit for i in items) and not any(i.variable or i.kind in ("equality", "inequality") for i in items):
        raise FormulaError("numbers cannot stand without a symbol")


def _issues(text, known, formulas):
    parts = text.split("$")
    if len(parts) > 1 and not formulas:
        yield "Formulas are not allowed in this field."
        return
    if len(parts) % 2 == 0:
        yield "Every formula needs one opening and one closing dollar sign."
        return
    for index, part in enumerate(parts):
        if index % 2:
            if TOKEN.search(part):
                yield "Keep metric placeholders outside formulas."
                continue
            try:
                check_formula(part, known)
            except FormulaError as exc:
                yield f"Correct the formula ${' '.join(part.split())[:120]}$, because {exc}."
        else:
            # A neighbouring factor or exponent would change the measured value.
            if ((index and re.match(r"\s*\{\{", part))
                    or (index < len(parts) - 1 and re.search(r"\}\}\s*$", part))):
                yield "Separate metric placeholders and formulas with words."
            if "\\" in part:
                yield "Put LaTeX commands inside a formula between single dollar signs."
            if any(unicodedata.category(c) in ("Nd", "Nl", "No") for c in TOKEN.sub("", part)):
                yield "Numbers outside formulas must be registered metric placeholders."


def check_text(text, known, *, formulas=True, legacy=False):
    """Return distinct corrections, preserving the first-only policy for earlier studies."""
    issues = _issues(text, known, formulas)
    return next(issues, "") if legacy else " ".join(dict.fromkeys(issues))


ESCAPES = {**{c: "\\" + c for c in "\\[]*_|#~^@"}, "$": "&#36;", "`": "&#96;"}


def escape(text):
    """Keep one line of text literal in Pandoc, including its math and citation syntax."""
    return "".join(ESCAPES.get(c, c) for c in html.escape(text, quote=False))


def line(text):
    return escape(" ".join(text.split()))


def body(text, values):
    """Render paragraphs and checked formulas without opening any other Markdown block."""
    paragraphs = []
    for paragraph in re.split(r"\n[^\S\n]*(?:\n[^\S\n]*)+", re.sub(r"\r\n?", "\n", text.strip())):
        parts = re.sub(r"\s+", " ", paragraph.strip()).split("$")
        alone = len(parts) == 3 and not parts[0] and parts[2] in ("", ".", ",")
        for index, part in enumerate(parts):
            if index % 2:
                # Spaces keep a comparison from looking like an HTML tag to simpler readers.
                source = re.sub(r"\s*([<>])\s*", r" \1 ", part).strip()
                parts[index] = "$" + (r"\displaystyle " if alone else "") + source + "$"
            else:
                parts[index] = escape(TOKEN.sub(lambda match: str(values[match[1]]), part))
        result = "".join(parts)
        if re.match(r"[-+:=]", result):
            result = "\\" + result
        # Letters, Roman numerals and substituted integers can also start a Pandoc list.
        result = re.sub(r"^(\(?(?:\d+|[A-Za-z]|[ivxlcdmIVXLCDM]+))([.)])(?=\s|$)", r"\1\\\2", result)
        paragraphs.append(result)
    return "\n\n".join(paragraphs)
