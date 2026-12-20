"""``imsmanifest.xml`` für SCORM 1.2 und SCORM 2004 4th Edition (Stufe 3.3, ADR 0001).

Ein SCO je Kurs, kein Sequencing außer der Bestehensgrenze.
Der Player setzt Status und Erfolg selbst (V1); ``minNormalizedMeasure`` steht in
2004 nur zusätzlich im Manifest. In 1.2 bewusst keine ``masteryscore``: manche
LMS überschreiben sonst den Status, den der Player meldet.

Gebaut mit ElementTree, damit Titel aus dem Kurs immer korrekt maskiert sind.
XSD-Dateien liegen nicht im Paket (Entscheidung Stufe 3); die Tests prüfen das
2004-Manifest gegen die XSDs.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

XSI = "http://www.w3.org/2001/XMLSchema-instance"

NS12 = {
    "": "http://www.imsproject.org/xsd/imscp_rootv1p1p2",
    "adlcp": "http://www.adlnet.org/xsd/adlcp_rootv1p2",
}
LOC12 = (
    "http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd "
    "http://www.imsglobal.org/xsd/imsmd_rootv1p2p1 imsmd_rootv1p2p1.xsd "
    "http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd"
)

NS2004 = {
    "": "http://www.imsglobal.org/xsd/imscp_v1p1",
    "adlcp": "http://www.adlnet.org/xsd/adlcp_v1p3",
    "adlseq": "http://www.adlnet.org/xsd/adlseq_v1p3",
    "adlnav": "http://www.adlnet.org/xsd/adlnav_v1p3",
    "imsss": "http://www.imsglobal.org/xsd/imsss",
}
LOC2004 = (
    "http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd "
    "http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd "
    "http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd "
    "http://www.adlnet.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd "
    "http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd"
)


def _q(ns: dict, prefix: str, name: str) -> str:
    return f"{{{ns[prefix]}}}{name}"


def _identifier(course_id: str, version: int | None) -> str:
    return f"scormit-{course_id}" + (f"-v{version}" if version else "")


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = text
    return el


def _serialize(root: ET.Element, ns: dict) -> bytes:
    for prefix, uri in ns.items():
        ET.register_namespace(prefix, uri)
    ET.register_namespace("xsi", XSI)
    ET.indent(root, space="  ")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"


def scorm12(course: dict, version: int | None, files: list[str]) -> bytes:
    q = lambda p, n: _q(NS12, p, n)  # noqa: E731
    root = ET.Element(q("", "manifest"), {
        "identifier": _identifier(course["id"], version),
        "version": str(version or 1),
        f"{{{XSI}}}schemaLocation": LOC12,
    })
    meta = _sub(root, q("", "metadata"))
    _sub(meta, q("", "schema"), "ADL SCORM")
    _sub(meta, q("", "schemaversion"), "1.2")
    orgs = _sub(root, q("", "organizations"), default="org")
    org = _sub(orgs, q("", "organization"), identifier="org")
    _sub(org, q("", "title"), course["title"])
    item = _sub(org, q("", "item"), identifier="item", identifierref="res", isvisible="true")
    _sub(item, q("", "title"), course["title"])
    resources = _sub(root, q("", "resources"))
    res = _sub(resources, q("", "resource"), identifier="res", type="webcontent", href="index.html",
               **{q("adlcp", "scormtype"): "sco"})
    for path in sorted(files):
        _sub(res, q("", "file"), href=path)
    return _serialize(root, NS12)


def scorm2004(course: dict, version: int | None, files: list[str]) -> bytes:
    q = lambda p, n: _q(NS2004, p, n)  # noqa: E731
    root = ET.Element(q("", "manifest"), {
        "identifier": _identifier(course["id"], version),
        "version": str(version or 1),
        f"{{{XSI}}}schemaLocation": LOC2004,
    })
    meta = _sub(root, q("", "metadata"))
    _sub(meta, q("", "schema"), "ADL SCORM")
    _sub(meta, q("", "schemaversion"), "2004 4th Edition")
    orgs = _sub(root, q("", "organizations"), default="org")
    org = _sub(orgs, q("", "organization"), identifier="org")
    _sub(org, q("", "title"), course["title"])
    item = _sub(org, q("", "item"), identifier="item", identifierref="res", isvisible="true")
    _sub(item, q("", "title"), course["title"])
    passing = int(course["settings"].get("passingScore", 0))
    if passing > 0:
        seq = _sub(item, q("imsss", "sequencing"))
        objectives = _sub(seq, q("imsss", "objectives"))
        primary = _sub(objectives, q("imsss", "primaryObjective"), objectiveID="primary", satisfiedByMeasure="true")
        _sub(primary, q("imsss", "minNormalizedMeasure"), f"{passing / 100:.2f}")
    resources = _sub(root, q("", "resources"))
    res = _sub(resources, q("", "resource"), identifier="res", type="webcontent", href="index.html",
               **{q("adlcp", "scormType"): "sco"})
    for path in sorted(files):
        _sub(res, q("", "file"), href=path)
    return _serialize(root, NS2004)
