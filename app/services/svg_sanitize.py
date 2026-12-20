"""SVG bereinigen per Allowlist (Stufe 2.3).

Parsen mit ``defusedxml`` (keine DTD, keine Entitäten, kein externes Laden).
Es bleiben nur bekannte Form-, Text-, Verlaufs- und Strukturelemente mit
Darstellungsattributen. Alles andere fällt weg: ``script``, ``style``,
``foreignObject``, ``image``, Animationen, Event-Handler (``on*``) und Verweise,
die nicht auf ein Element derselben Datei zeigen (``href="#id"``).

Ausgeliefert wird SVG zusätzlich mit ``Content-Security-Policy: sandbox``
(siehe ``routers/media.py``); die Bereinigung ist die erste Schicht, nicht die
einzige.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ELEMENTS = {
    "svg", "g", "defs", "symbol", "use", "title", "desc",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath",
    "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern", "marker",
}

ATTRIBUTES = {
    # Struktur und Geometrie
    "id", "class", "viewBox", "preserveAspectRatio", "width", "height", "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "rx", "ry", "fx", "fy", "d", "points", "transform", "pathLength", "version",
    "dx", "dy", "rotate", "textLength", "lengthAdjust", "startOffset", "role", "aria-label", "aria-hidden",
    "lang",
    # Verläufe, Muster, Masken, Marker
    "offset", "gradientUnits", "gradientTransform", "spreadMethod", "patternUnits", "patternContentUnits",
    "patternTransform", "clipPathUnits", "maskUnits", "maskContentUnits", "markerWidth", "markerHeight",
    "markerUnits", "refX", "refY", "orient",
    # Darstellung
    "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "opacity",
    "stop-color", "stop-opacity", "clip-path", "clip-rule", "mask", "marker-start", "marker-mid",
    "marker-end", "color", "display", "visibility", "vector-effect", "shape-rendering", "paint-order",
    "font-family", "font-size", "font-weight", "font-style", "text-anchor", "dominant-baseline",
    "alignment-baseline", "letter-spacing", "word-spacing", "text-decoration", "writing-mode", "style",
}

# Attribute, in denen url(...) erlaubt ist – aber nur url(#id).
_URL = re.compile(r"url\s*\(", re.IGNORECASE)
_LOCAL_URL = re.compile(r"url\s*\(\s*['\"]?#[A-Za-z0-9_.:-]+['\"]?\s*\)", re.IGNORECASE)
_BAD_STYLE = re.compile(r"(expression|javascript:|@import|behavior|-moz-binding|\\)", re.IGNORECASE)


class SvgRejected(ValueError):
    """Datei ist kein (bereinigbares) SVG."""


def _local(tag: str) -> tuple[str | None, str]:
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return None, tag


def _safe_value(value: str) -> bool:
    if _BAD_STYLE.search(value):
        return False
    if _URL.search(value):
        # Jedes url(...) muss ein lokales #id sein.
        return len(_URL.findall(value)) == len(_LOCAL_URL.findall(value))
    return True


def _clean(el: ET.Element) -> None:
    for child in list(el):
        if not isinstance(child.tag, str):  # Kommentare, Verarbeitungsanweisungen
            el.remove(child)
            continue
        ns, name = _local(child.tag)
        if ns != SVG_NS or name not in ELEMENTS:
            el.remove(child)
            continue
        _clean(child)
    for key in list(el.attrib):
        ns, name = _local(key)
        value = el.attrib[key]
        keep = False
        if name == "href" and ns in (None, XLINK_NS):
            keep = value.startswith("#")
        elif ns is None and name in ATTRIBUTES:
            keep = _safe_value(value)
        if not keep:
            del el.attrib[key]
        elif ns == XLINK_NS:
            # xlink:href → href (SVG 2), spart den xlink-Namensraum.
            del el.attrib[key]
            el.set("href", value)


def sanitize(data: bytes) -> bytes:
    """Bereinigtes SVG als UTF-8; ``SvgRejected``, wenn es keins ist."""
    try:
        root = SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (DefusedXmlException, ET.ParseError, ValueError) as exc:
        raise SvgRejected(str(exc)) from exc
    ns, name = _local(root.tag)
    if ns != SVG_NS or name != "svg":
        raise SvgRejected("Wurzelelement ist nicht <svg>.")
    _clean(root)
    ET.register_namespace("", SVG_NS)
    out = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    return out


def looks_like_svg(data: bytes) -> bool:
    head = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith(b"<?xml") or head.startswith(b"<svg") or head.startswith(b"<!--")


_NUM = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(px)?\s*$")


def dimensions(svg: bytes) -> tuple[int | None, int | None]:
    """Breite/Höhe aus width/height oder viewBox, sonst (None, None)."""
    root = ET.fromstring(svg)
    w, h = root.get("width"), root.get("height")
    if w and h and _NUM.match(w) and _NUM.match(h):
        return round(float(_NUM.match(w).group(1))), round(float(_NUM.match(h).group(1)))
    box = (root.get("viewBox") or "").replace(",", " ").split()
    if len(box) == 4:
        try:
            return round(float(box[2])), round(float(box[3]))
        except ValueError:
            pass
    return None, None
