"""Deterministic gates; candidate content is never executed."""
import hashlib
import json
import re
import difflib
from pathlib import Path

TARGETS = {
    "SKILL.md",
    "references/plus-mode/workflow.md",
    "references/pro-mode/workflow.md",
}
MAX_DOC = 14000


class Blocked(Exception):
    """Expected, safe-to-display diagnostic."""


def must(condition, message):
    if not condition:
        raise Blocked(message)


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def parse(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            must(k not in result, "Duplicate JSON key")
            result[k] = v
        return result

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        raise Blocked("Invalid JSON") from None


def read(path, limit=MAX_DOC, *, normalize=True):
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    must(len(raw) <= limit, "File exceeds supported size")
    text = raw.decode("utf-8")
    return text.replace("\r\n", "\n") if normalize else text


def path_for(root, target):
    must(type(target) is str and target in TARGETS, "Target is not an allowed skill document")
    current = root
    for part in Path(target).parts:
        current /= part
        must(not current.is_symlink() and not current.is_junction(), "Target path cannot traverse links")
    must(current.is_file(), "Skill document is missing")
    return current


def rubric(raw):
    doc = parse(raw)
    must(type(doc) is dict and set(doc) == {"keep", "improve"}, "Expected keep and improve case lists")
    ids = set()
    for group in ("keep", "improve"):
        rules = doc[group]
        must(type(rules) is list and 1 <= len(rules) <= 16, "Each case list needs 1–16 cases")
        for rule in rules:
            must(type(rule) is dict and set(rule) == {"id", "kind", "value"}, "Invalid case fields")
            key, kind, value = rule["id"], rule["kind"], rule["value"]
            must(type(key) is str and re.fullmatch(r"[a-z0-9_-]{1,48}", key) and key not in ids, "Invalid or duplicate case ID")
            must(type(kind) is str and kind in ("contains", "absent", "heading", "ordered"), "Unknown case kind")
            seq = value if kind == "ordered" else [value]
            must(type(seq) is list and 1 <= len(seq) <= 8 and
                 all(type(v) is str and 0 < len(v) <= 300 and v.strip() for v in seq), "Invalid case value")
            ids.add(key)
    return doc


def visible(doc):
    # A deliberately small Markdown scanner, not a renderer. Ignore HTML comments
    # and fenced examples so a hidden keyword cannot satisfy a test.
    doc = re.sub(r"<!--.*?(?:-->|\Z)", "", doc, flags=re.S)
    buf, fence = [], None
    for line in doc.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        else:
            buf.append(line)
    return "\n".join(buf)


def evaluate(doc, rules):
    doc = visible(doc)
    result = {}
    headings = {m.group(1).strip() for m in re.finditer(r"^#{1,6}[ \t]+(.+)$", doc, re.M)}
    for r in rules:
        kind, val = r["kind"], r["value"]
        if kind == "ordered":
            position = 0
            ok = True
            for needle in val:
                found = doc.find(needle, position)
                if found < 0:
                    ok = False
                    break
                position = found + len(needle)
        else:
            ok = (val in headings if kind == "heading"
                  else val not in doc if kind == "absent" else val in doc)
        result[r["id"]] = ok
    return result


def baseline_gate(original, rules):
    must(all(evaluate(original, rules["keep"]).values()), "Baseline already fails a keep case")
    failures = [k for k, ok in evaluate(original, rules["improve"]).items() if not ok]
    must(failures, "No measurable improvement: every improve case already passes")
    return failures


def candidate_gate(original, current, candidate, rules):
    must(type(candidate) is str and candidate.endswith("\n") and "\r" not in candidate
         and "\x00" not in candidate and len(candidate.encode("utf-8")) <= MAX_DOC,
         "Invalid candidate text")
    must(candidate != current and candidate != original, "No effective change")

    def front(text):
        return re.match(r"\A---\n.*?\n---\n", text, re.S)

    a, b = front(original), front(candidate)
    must((a.group() if a else None) == (b.group() if b else None), "Front matter changed")
    old_links = set(re.findall(r"\]\(([^)\n]+)\)", original))
    new_links = set(re.findall(r"\]\(([^)\n]+)\)", candidate))
    must(old_links == new_links, "Existing Markdown link targets must remain unchanged")
    a, b = original.splitlines(), candidate.splitlines()
    edits = sum(max(i2-i1, j2-j1) for op, i1, i2, j1, j2
                in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal")
    must(edits <= 40, "Change exceeds the 40-line review scope")
    ruleset = rules["keep"] + rules["improve"]
    report = evaluate(candidate, ruleset)
    failed = [key for key, ok in report.items() if not ok]
    must(not failed, "Failed cases: " + ", ".join(failed))
    return report
