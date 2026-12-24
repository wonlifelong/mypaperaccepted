"""Explicit Boolean grammar; ordinary lines retain provider relevance search."""
import re
import unicodedata

TOKENS = re.compile(r'"[^"]+"|[()]|[^\s()"]+')
OPS = {"AND", "OR", "NOT"}


def norm(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def contains(text, term):
    def comparable(value):
        return re.sub(r"[ ‐‑-]+", " ", norm(value)).strip()

    word = comparable(term)
    if not word:
        return False
    # Latin words need boundaries; CJK phrases may occur without spaces.
    prefix = r"(?<![a-z0-9])" if word[0].isascii() and word[0].isalnum() else ""
    suffix = r"(?![a-z0-9])" if word[-1].isascii() and word[-1].isalnum() else ""
    return bool(re.search(prefix + re.escape(word) + suffix, comparable(text)))


def tokenize(query):
    query = query.replace("“", '"').replace("”", '"').strip()
    tokens = TOKENS.findall(query)
    if not tokens or len(tokens) > 100 or len(query) > 1500 or TOKENS.sub("", query).strip():
        raise ValueError("检索式为空、过长或含有未闭合的引号。")
    return [t.upper() if t.upper() in OPS else t for t in tokens]


def parse(query):
    tokens = tokenize(query)
    if all(t not in OPS | {"(", ")"} and not t.startswith('"') for t in tokens):
        return ("plain", " ".join(tokens))
    i = 0

    def peek():
        return tokens[i] if i < len(tokens) else None

    def take():
        nonlocal i
        t = peek()
        i += 1
        return t

    def atom():
        t = take()
        if t == "NOT":
            return ("NOT", atom())
        if t == "(":
            node = disjunction()
            if take() != ")":
                raise ValueError("括号没有配对。")
            return node
        if t is None or t in OPS | {")"}:
            raise ValueError("布尔运算符缺少检索词。")
        return ("phrase" if t.startswith('"') else "term", t.strip('"'))

    def conjunction():
        node = atom()
        while peek() not in {None, "OR", ")"}:
            if peek() == "AND":
                take()
            node = ("AND", node, atom())
        return node

    def disjunction():
        node = conjunction()
        while peek() == "OR":
            take()
            node = ("OR", node, conjunction())
        return node

    result = disjunction()
    if peek() is not None:
        raise ValueError("括号或运算符位置不正确。")
    return result


def render(node, source=""):
    op, *args = node
    if op == "plain":
        return args[0]
    if op == "phrase":
        return '"' + args[0] + '"'
    if op == "term":
        return args[0]
    if op == "NOT":
        return ("-" if source == "Semantic Scholar" else "NOT ") + render(args[0], source)
    join = {"AND": " + ", "OR": " | "}.get(op) if source == "Semantic Scholar" else None
    return "(" + (join or f" {op} ").join(render(n, source) for n in args) + ")"


def crossref_branches(node, neg=False):
    """Build bounded positive candidate queries; local AST evaluates the full query."""
    op, *a = node
    if op == "NOT":
        return crossref_branches(a[0], not neg)
    if op in {"AND", "OR"}:
        left, right = (crossref_branches(n, neg) for n in a)
        if (op == "AND") != neg:
            result = [x + y for x in left for y in right]
        else:
            result = left + right
        if len(result) > 16:
            raise ValueError("Crossref 检索式展开超过 16 个候选分支，请拆成多行。")
        return result
    return [[]] if neg else [[a[0]]]


def matches(node, fields, *, incomplete=False, negated=False):
    """Allow missing positive evidence, but keep visible exclusions binding."""
    op, *a = node
    if op == "plain":
        return True
    if op == "NOT":
        return not matches(a[0], fields, incomplete=incomplete, negated=not negated)
    if op == "AND":
        return all(matches(n, fields, incomplete=incomplete, negated=negated) for n in a)
    if op == "OR":
        return any(matches(n, fields, incomplete=incomplete, negated=negated) for n in a)
    if incomplete and not negated:
        return True
    return any(contains(field, a[0]) for field in fields)


def expand(query, groups):
    """Only expand explicitly registered aliases. Preserve negative clauses via AST."""
    query = query.replace("“", '"').replace("”", '"')
    aliases = {}
    for group in groups:
        terms = group["terms"]
        for term in terms:
            aliases[norm(term)] = terms
    if not aliases:
        return query
    parts = sorted(aliases, key=len, reverse=True)
    pattern = re.compile(r'"[^"]+"|' + "|".join(
        (r"(?<![A-Za-z0-9])" if a[0].isascii() else "") + re.escape(a)
        + (r"(?![A-Za-z0-9])" if a[-1].isascii() else "") for a in parts
    ), re.IGNORECASE)

    def replacement(m):
        terms = aliases.get(norm(m.group().strip('"')))
        return "(" + " OR ".join(f'"{t}"' for t in terms) + ")" if terms else m.group()

    return pattern.sub(replacement, query)

