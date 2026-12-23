"""Konkan's shipment service: SOAP 1.1, one operation, very 2009.

`handle` takes and returns raw XML so it can sit behind any web server or be called directly.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from defusedxml.ElementTree import fromstring

ENV = "http://schemas.xmlsoap.org/soap/envelope/"
NS = "http://konkancoldline.example/shipment"
ET.register_namespace("soap", ENV)
ET.register_namespace("kc", NS)


@lru_cache(maxsize=16)
def _index(path: Path) -> dict[str, ET.Element]:
    out = {}
    for node in ET.parse(path).getroot():
        out[node.findtext("LrNo", "")] = node
        out[node.findtext("ConsgnNo", "")] = node  # older customers quote this number instead
    return out


def _envelope(body: ET.Element) -> str:
    env = ET.Element(f"{{{ENV}}}Envelope")
    ET.SubElement(env, f"{{{ENV}}}Body").append(body)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(env, encoding="unicode")


def _fault(code: str, message: str) -> tuple[int, str]:
    fault = ET.Element(f"{{{ENV}}}Fault")
    ET.SubElement(fault, "faultcode").text = code
    ET.SubElement(fault, "faultstring").text = message
    return 500, _envelope(fault)


def handle(folder: Path, request: str) -> tuple[int, str]:
    try:
        op = fromstring(request).find(f"{{{ENV}}}Body/{{{NS}}}GetShipment")
    except ET.ParseError:
        return _fault("soap:Client", "Malformed XML")
    if op is None:
        return _fault("soap:Client", "Unknown operation")
    ref = (op.findtext(f"{{{NS}}}RefNo") or "").strip().upper()
    node = _index(folder / "shipments.xml").get(ref)
    if node is None:
        return _fault("soap:Server", "ERR-204 NO REC")
    reply = ET.Element(f"{{{NS}}}GetShipmentResponse")
    for child in node:
        ET.SubElement(reply, f"{{{NS}}}{child.tag}").text = child.text
    return 200, _envelope(reply)


def ask(ref: str) -> str:
    op = ET.Element(f"{{{NS}}}GetShipment")
    ET.SubElement(op, f"{{{NS}}}RefNo").text = ref
    return _envelope(op)


def read(xml: str) -> dict[str, str] | None:
    """Parse a reply. None means the service has no such shipment."""
    reply = fromstring(xml).find(f"{{{ENV}}}Body/{{{NS}}}GetShipmentResponse")
    return None if reply is None else {c.tag.split("}")[1]: c.text or "" for c in reply}
