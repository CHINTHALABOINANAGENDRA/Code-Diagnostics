"""Rule-based checks. Python code is parsed into an AST; other languages get simple pattern checks."""
import ast
import builtins
import re

BUILTIN_NAMES = set(dir(builtins))
MAX_FUNC_LINES = 50
MAX_ARGS = 6
MAX_NESTING = 4


def _f(line, severity, category, message, suggestion):
    return {"line": line, "severity": severity, "category": category,
            "message": message, "suggestion": suggestion, "source": "static"}


def _nesting_depth(node, depth=0):
    nest_types = (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.AsyncFor, ast.AsyncWith)
    deepest = depth
    for child in ast.iter_child_nodes(node):
        d = depth + 1 if isinstance(child, nest_types) else depth
        deepest = max(deepest, _nesting_depth(child, d))
    return deepest


def analyze_python(code):
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [_f(e.lineno or 1, "error", "syntax", f"Syntax error: {e.msg}",
                   "Fix the syntax on or just before this line.")]

    findings = []
    imported = {}
    used = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name != "*":
                    imported[a.asname or a.name] = node.lineno
        elif isinstance(node, ast.Name):
            used.add(node.id)
            if isinstance(node.ctx, ast.Store) and node.id in BUILTIN_NAMES:
                findings.append(_f(node.lineno, "warning", "shadowing",
                                   f"'{node.id}' shadows a Python built-in.",
                                   f"Rename the variable (e.g. '{node.id}_value')."))

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.args.defaults + [x for x in node.args.kw_defaults if x]:
                if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                    findings.append(_f(d.lineno, "error", "bug",
                                       "Mutable default argument is shared between calls.",
                                       "Use None as the default and create the object inside the function."))
            n_args = len(node.args.args) + len(node.args.kwonlyargs)
            if n_args > MAX_ARGS:
                findings.append(_f(node.lineno, "info", "design",
                                   f"Function '{node.name}' takes {n_args} arguments.",
                                   "Group related arguments into a dataclass or dict."))
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > MAX_FUNC_LINES:
                findings.append(_f(node.lineno, "info", "design",
                                   f"Function '{node.name}' is {length} lines long.",
                                   "Split it into smaller functions with one job each."))
            if _nesting_depth(node) > MAX_NESTING:
                findings.append(_f(node.lineno, "warning", "complexity",
                                   f"Function '{node.name}' nests blocks more than {MAX_NESTING} levels deep.",
                                   "Use early returns or helper functions to flatten the logic."))
            for a in node.args.args:
                if a.arg in BUILTIN_NAMES:
                    findings.append(_f(node.lineno, "warning", "shadowing",
                                       f"Parameter '{a.arg}' shadows a Python built-in.",
                                       f"Rename it (e.g. '{a.arg}_value')."))

        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                findings.append(_f(node.lineno, "warning", "error-handling",
                                   "Bare 'except:' also catches KeyboardInterrupt and SystemExit.",
                                   "Catch the specific exceptions you expect."))
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                findings.append(_f(node.lineno, "warning", "error-handling",
                                   "Exception is silently swallowed.",
                                   "Log the error or handle it explicitly."))

        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("eval", "exec"):
                findings.append(_f(node.lineno, "error", "security",
                                   f"'{node.func.id}()' can execute arbitrary code.",
                                   "Use ast.literal_eval or a safe parser instead."))

        elif isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(right, ast.Constant) and right.value is None:
                    findings.append(_f(node.lineno, "info", "style",
                                       "Comparing to None with '=='/'!='.",
                                       "Use 'is None' or 'is not None'."))
                if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Constant) \
                        and isinstance(right.value, (str, int, float)) and not isinstance(right.value, bool):
                    findings.append(_f(node.lineno, "warning", "bug",
                                       "'is' compares identity, not value, for literals.",
                                       "Use '==' or '!=' to compare values."))

        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.right, ast.Constant) and node.right.value == 0:
                findings.append(_f(node.lineno, "error", "bug",
                                   "Division by zero.", "Check the divisor before dividing."))

        elif isinstance(node, ast.Assert) and isinstance(node.test, ast.Tuple) and node.test.elts:
            findings.append(_f(node.lineno, "error", "bug",
                               "Assert on a non-empty tuple is always true.",
                               "Remove the parentheses around the condition and message."))

        if hasattr(node, "body") and isinstance(node.body, list):
            for i, stmt in enumerate(node.body[:-1]):
                if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    findings.append(_f(node.body[i + 1].lineno, "warning", "bug",
                                       "Unreachable code after return/raise/break/continue.",
                                       "Remove this code or fix the control flow."))
                    break

    # __all__ and attribute access count as usage via ast.Name already
    for name, line in imported.items():
        if name not in used:
            findings.append(_f(line, "info", "unused",
                               f"'{name}' is imported but never used.", "Remove the unused import."))
    return findings


GENERIC_RULES = [
    (re.compile(r"\b(TODO|FIXME|HACK)\b"), "info", "maintenance", "Unfinished work marker.",
     "Resolve it or track it in an issue."),
]
JS_RULES = [
    (re.compile(r"(?<![=!<>])==(?!=)"), "warning", "bug", "Loose equality '==' performs type coercion.",
     "Use '===' unless coercion is intended."),
    (re.compile(r"\bvar\s+\w+"), "info", "style", "'var' has function scope and hoisting surprises.",
     "Use 'let' or 'const'."),
    (re.compile(r"\beval\s*\("), "error", "security", "'eval()' can execute arbitrary code.",
     "Avoid eval; use JSON.parse or a safe alternative."),
    (re.compile(r"\.innerHTML\s*="), "warning", "security", "Assigning innerHTML can enable XSS.",
     "Use textContent or sanitize the input."),
    (re.compile(r"\bconsole\.log\("), "info", "style", "Leftover console.log.", "Remove debug logging."),
]


def analyze_generic(code, language):
    findings = []
    rules = GENERIC_RULES + (JS_RULES if language in ("javascript", "typescript") else [])
    for i, line in enumerate(code.splitlines(), 1):
        for rx, sev, cat, msg, sug in rules:
            if rx.search(line):
                findings.append(_f(i, sev, cat, msg, sug))
        if len(line) > 120:
            findings.append(_f(i, "info", "style", f"Line is {len(line)} characters long.",
                               "Wrap it to 120 characters or fewer."))
    return findings


def analyze(code, language):
    if language == "python":
        return analyze_python(code) + analyze_generic(code, language)
    return analyze_generic(code, language)
