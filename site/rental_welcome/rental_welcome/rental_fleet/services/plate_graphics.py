"""Inert registration-sign graphics using the approved normative outlines."""

from functools import lru_cache
import json
from pathlib import Path
import re


_PLATE = re.compile(r"[АВЕКМНОРСТУХ][0-9]{3}[АВЕКМНОРСТУХ]{2} 18")
_LETTER_NAMES = dict(zip("АВЕКМНОРСТУХ", "a b e k m n o r s t u x".split()))
_POSITIONS = ((33, 36), (96, 18), (152, 18), (208, 18), (270, 36), (326, 36))


@lru_cache(maxsize=1)
def _outlines() -> dict:
    path = Path(__file__).resolve().parents[1] / "data" / "plate_glyphs" / "outlines.json"
    return json.loads(path.read_text(encoding="utf-8"))


def build_registration_plate(registration_plate: str) -> str:
    """Return a 520×112 SVG for a Cyrillic type-1 sign with region 18.

    Only the project's exact ``А123МР 18`` form is accepted. Paths are static
    outlines, never user-supplied SVG or an installed font. Spacing follows
    the approved screen reference; it is not a manufacturing specification.
    """
    if not isinstance(registration_plate, str):
        raise TypeError("Registration plate must be a string")
    if _PLATE.fullmatch(registration_plate) is None:
        raise ValueError("Expected a Cyrillic registration plate such as А123МР 18")

    glyphs = _outlines()
    label = registration_plate.replace(" ", "")
    definitions = {}
    placements = []
    for character, (x, y) in zip(registration_plate[:6], _POSITIONS):
        if character in _LETTER_NAMES:
            name = "letter-" + _LETTER_NAMES[character]
            glyph = glyphs["letters"][character]
        else:
            name = "number-" + character
            glyph = glyphs["digits"][character]
        definitions[name] = glyph["path"]
        placements.append(f'<use href="#{name}" transform="translate({x} {y})"/>')
    for character, x in (("1", 416), ("8", 457)):
        name = "region-" + character
        definitions[name] = glyphs["regions"][character]["path"]
        placements.append(f'<use href="#{name}" transform="translate({x} 14)"/>')
    definitions["rus"] = glyphs["marks"]["RUS"]["path"]
    placements.append('<use href="#rus" transform="translate(404 79)"/>')
    paths = [f'<path id="{name}" fill-rule="evenodd" d="{path}"/>' for name, path in definitions.items()]
    return "\r\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="520" height="112" viewBox="0 0 520 112" role="img" aria-label="{label}">',
        f"<title>{label}</title>",
        '<rect x="0.5" y="0.5" width="519" height="111" rx="13" fill="#fdfdfb" stroke="#797b79"/>',
        '<rect x="5" y="5" width="510" height="102" rx="10" fill="none" stroke="#111" stroke-width="3"/>',
        '<path d="M393 6.5V105.5" fill="none" stroke="#111" stroke-width="3"/>',
        "<defs>",
        *paths,
        "</defs>",
        '<g fill="#111">',
        *placements,
        "</g>",
        '<path d="M469 79H505V99H469Z" fill="#fff" stroke="#111" stroke-width="0.6"/>',
        '<path d="M469.3 85.7667H504.7V92.2333H469.3Z" fill="#0039a6"/>',
        '<path d="M469.3 92.2333H504.7V98.7H469.3Z" fill="#d52b1e"/>',
        "</svg>",
        "",
    ])
