"""The shipped AAO scripts and the profiles that call them must match."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUP = "aao_touch"


def _scripts() -> list[tuple[str, str, str]]:
    root = ET.parse(ROOT / "config" / "aao" / "aao_touch_scripts.xml").getroot()
    return [
        (s.findtext("group"), s.findtext("label"), s.findtext("script"))
        for s in root.iter("Script")
    ]


def test_scripts_are_well_formed():
    scripts = _scripts()
    labels = [label for _, label, _ in scripts]
    assert len(labels) == len(set(labels))
    for group, label, code in scripts:
        assert group == GROUP
        # AAO reserves "-" and ":" in script names.
        assert re.fullmatch(r"[a-z0-9_]+", label)
        assert code and "\n" not in code
        assert code.count("{") == code.count("}")
        assert code.count("(") == code.count(")")


def test_profiles_and_scripts_match():
    called = set()
    for path in (ROOT / "config" / "aircraft").glob("*.json"):
        if path.name.endswith(".local.json"):  # personal profile, not part of the repository
            continue
        events = re.findall(r'"event"\s*:\s*"([^"]*)"', path.read_text(encoding="utf-8"))
        names = {e for e in events if "-" in e}  # without "-" it is a simulator event
        assert all(e.startswith(f"{GROUP}-{path.stem}_") for e in names), path.name
        called |= names
    assert called == {f"{GROUP}-{label}" for _, label, _ in _scripts()}
