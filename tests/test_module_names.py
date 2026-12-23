"""Dec 23, render 1203: a module-level name bound a second time hands every function in the module the later value, wherever
the function sits. The road-closure rule's new _CHARITY_DRIVE_RE replaced the category rule's own (a bar owner's giveaway was
filed as food & drink), and the sweep it prompted found seven older ones: the customer-campus rule of render 1128 read the sports
variants' campus list, the personnel-repeat check read the charged-person check's role pattern, the victim count read numbers as
text ("two" became "2", never equal to 2), and the headline-spelling check compared lowercase words with a capitalized list."""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "ftworthtv"


def _rebinds(path: Path) -> list[str]:
    """Names a module binds twice at its top level to different values; a later value built from the name itself
    (ONLINE_TOOL_NAMES = frozenset(... for n in ONLINE_TOOL_NAMES)) extends it and is no rebinding."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    first: dict[str, tuple[int, str]] = {}
    bad = []
    for node in tree.body:
        bound: list[tuple[str, ast.AST]] = []
        if isinstance(node, ast.Assign):
            bound = [(t.id, node.value) for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            bound = [(node.target.id, node.value)]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound = [(node.name, node)]
        for name, value in bound:
            text = ast.get_source_segment(src, value) or ""
            if name in first and first[name][1] != text:
                extends = not isinstance(value, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and any(
                    isinstance(n, ast.Name) and n.id == name for n in ast.walk(value))
                if not extends:
                    bad.append(f"{path.relative_to(SRC.parent)}:{node.lineno} {name} (first bound at line {first[name][0]})")
            first.setdefault(name, (node.lineno, text))
    return bad


def test_no_module_binds_a_name_twice_to_different_values():
    bad = [b for p in sorted(SRC.rglob("*.py")) for b in _rebinds(p)]
    assert not bad, bad


def test_each_rule_reads_its_own_pattern():
    from ftworthtv import writer
    from ftworthtv.filters import _victim_count, same_personnel_news, same_small_city_arrest
    from ftworthtv.images import library
    assert _victim_count("Two people shot in Haltom City; man arrested") == 2 == _victim_count("2 people shot in Haltom City")
    assert _victim_count("Arrest made after shooting that wounded 3 teens") == 3
    # the reading the page has used since Nov 26 stays ("3 injured", "1 dead", "Two killed"), now as a number, and a count of
    # toys or meals is no victim count
    assert _victim_count("Investigation underway after 3 injured in Fort Worth shooting") == 3
    assert _victim_count("Two killed, two critically injured in late-night two-vehicle crash in south Fort Worth") == 2
    assert _victim_count("Dallas police seek suspects after Grinches allegedly steal toys meant for 1,700 kids") is None
    assert "north" in writer._PLACE_FIRST_WORDS and "Fort" in writer._NOT_FIRST_NAMES
    assert {"schools", "keller-isd", "baylor"} <= library.CUSTOMER_CAMPUS_TOPICS
    assert same_personnel_news("Keller ISD superintendent Rick Westfall resigns", "",
                               "Keller ISD superintendent Rick Westfall resigns amid board dispute")
    assert not same_small_city_arrest("Two people shot in Haltom City; man arrested", "",
                                      "Three people shot in Haltom City; man arrested")
