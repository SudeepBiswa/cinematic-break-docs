"""Doxygen input filter for Jinja templates and JavaScript files.

Doxygen cannot parse JavaScript, so this filter rewrites a file into C++-style
declarations that Doxygen understands: the file's header comment becomes the
@file block, and every JavaScript function becomes a declaration preceded by its
/** ... */ comment. Usage (set by FILTER_PATTERNS in the Doxyfile):
    python tools/doxy_js_filter.py <path-to-file>
"""

import os
import re
import sys

JINJA_HEADER = re.compile(r"^\s*\{#-?(.*?)-?#\}", re.S)
JS_HEADER = re.compile(r"^\s*/\*\*?(.*?)\*/", re.S)
SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)
DOC = r"(?:(/\*\*(?:(?!\*/).)*\*/)\s*)?"  # optional doc comment directly above
NAME = r"([A-Za-z_$][\w$]*)"
FUNCTION_DECL = re.compile(DOC + r"(?:async\s+)?function\s*\*?\s*" + NAME + r"\s*\(([^)]*)\)", re.S)
ASSIGNED_FUNC = re.compile(
    DOC + r"(?:(const|let|var)\s+|(?:[A-Za-z_$][\w$]*\.)+)" + NAME
    + r"\s*=\s*(?:async\s*)?(?:function\s*[\w$]*\s*\(([^)]*)\)|\(([^)]*)\)\s*=>|([A-Za-z_$][\w$]*)\s*=>)",
    re.S,
)


def escape(doc):
    """Keep prose literal: "<id>" is not an HTML tag and "#modal" is not a link request."""
    doc = re.sub(r"</?(\w+)>", lambda m: m.group(0).replace("<", "\\<").replace(">", "\\>"), doc)
    return re.sub(r"(?<![\\\w])#(?=\w)", r"\\#", doc)


def header_block(text, name, pattern):
    """Return the file's leading comment as a Doxygen @file block."""
    match = pattern.match(text)
    body = match.group(1).strip("*\n ") if match else ""
    lines = [line.strip().lstrip("*").strip() for line in body.splitlines()]
    if not any(line.startswith("@file") for line in lines):
        lines.insert(0, "@file " + name)
    return escape("/**\n" + "\n".join(" * " + line for line in lines) + "\n */\n")


def params(raw):
    """Turn a JavaScript parameter list into untyped C++ parameters ("var name")."""
    names = []
    for part in (raw or "").split(","):
        part = part.split("=")[0].strip().lstrip(".")
        if re.fullmatch(r"[A-Za-z_$][\w$]*", part):
            names.append("var " + part)
    return ", ".join(names)


def functions(script):
    """Yield (doc comment, name, params) for every named JavaScript function."""
    found = []
    for match in FUNCTION_DECL.finditer(script):
        found.append((match.start(2), match.group(1), match.group(2), match.group(3)))
    for match in ASSIGNED_FUNC.finditer(script):
        doc, keyword, name = match.group(1), match.group(2), match.group(3)
        if not keyword and not doc:
            continue  # undocumented handler assigned to a property (e.g. button.onclick): an inline callback
        raw = match.group(4) or match.group(5) or match.group(6)
        found.append((match.start(3), doc, name, raw))
    for _, doc, name, raw in sorted(found):
        yield doc, name, params(raw)


def convert(path):
    """Return the Doxygen-readable version of a template or JavaScript file."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    name = os.path.basename(path)
    if path.lower().endswith(".html"):
        out = header_block(text, name, JINJA_HEADER)
        script = "\n".join(SCRIPT.findall(text))
    else:
        out = header_block(text, name, JS_HEADER)
        script = text
    for doc, func, args in functions(script):
        returns = "var " if doc and re.search(r"@returns?\b", doc) else "void "
        out += "\n" + (escape(doc) + "\n" if doc else "") + returns + func + "(" + args + ");\n"
    return out


def _selftest():
    sample = (
        "{#- @file x.html\n  @brief Demo page. -#}\n<script>\n"
        "/**\n * @brief Adds, see #panel and /join/<code>.\n * @param a First.\n * @return Sum.\n */\nfunction add(a, b = 2) { return a + b; }\n"
        "const tick = async () => {};\n/** @brief Closes. */\nwindow.onclick = function(event) {};\n"
        "btn.onclick = () => {};\n</script>"
    )
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_selftest.html")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(sample)
    try:
        result = convert(path)
    finally:
        os.remove(path)
    assert "@file x.html" in result and "@brief Demo page." in result
    assert "@brief Adds, see \\#panel and /join/\\<code\\>." in result
    assert "var add(var a, var b);" in result
    assert "void tick();" in result
    assert "@brief Closes." in result and "void onclick(var event);" in result
    assert result.count("void onclick") == 1  # the undocumented btn.onclick callback is skipped
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        _selftest()
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(convert(sys.argv[1]))
