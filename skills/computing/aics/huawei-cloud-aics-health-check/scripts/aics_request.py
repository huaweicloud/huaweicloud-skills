#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Request-body shaping shared by this skill's L1 (KooCLI), L2 (SDK) and L3 (bare API) layers.

One caller request has to reach every layer with an identical JSON body, otherwise the layer
that wins decides the payload shape by accident. Two rules keep that true:

* Precedence — ``--body-json`` is the base document and the caller's ``key=value`` parameters
  override it, because the explicit flag is the more recent statement of intent.
* Shape — ``metadata`` (and ``tags``) are declared ``Array of {key, value}`` by the AICS API.
  Handing them over as an object makes the service answer ``SYS.0400 expected ArrayList``;
  KooCLI's dotted ``--key.sub=value`` form cannot express a list of objects at all, so the
  dict used to travel unchanged through whichever layer won. Rewriting the object into the
  declared array makes the same request acceptable at L1, L2 and L3.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

# Body fields the AICS API declares as ``Array of {key, value}``.
PAIR_ARRAY_KEYS = ("metadata", "tags")


def _pair_value(value: Any) -> Any:
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _to_pair_array(value: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rewrite ``{key: value}`` into ``[{"key": ..., "value": ...}]``.

    Three input shapes are recognised, all of which callers actually produce:

    * ``{"key": "owner", "value": "team"}`` — one entry written out in full;
    * ``{"1": {"key": "owner", "value": "team"}}`` — the indexed form of the same entry;
    * ``{"owner": "team"}`` — the compact map form.
    """
    if not value:
        return []
    if "key" in value and "value" in value and len(value) == 2:
        return [value]
    entries: List[Dict[str, Any]] = []
    for key, item in value.items():
        if isinstance(item, dict) and ("key" in item or "value" in item):
            entry = dict(item)
            entry.setdefault("key", str(key))
            entry.setdefault("value", "")
            entries.append(entry)
        else:
            entries.append({"key": str(key), "value": _pair_value(item)})
    return entries


def normalize_body(body: Any) -> Any:
    """Return ``body`` with every declared pair-array field in its array shape."""
    if not isinstance(body, dict):
        return body
    normalized = dict(body)
    for key in PAIR_ARRAY_KEYS:
        field = normalized.get(key)
        if isinstance(field, dict):
            normalized[key] = _to_pair_array(field)
    return normalized


def merge_body(body: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    """Merge ``params`` over a parsed ``--body-json`` document, then normalize the shape.

    ``params`` wins on collision: an explicit ``key=value`` is more specific than a document
    that may have been written for a different call.
    """
    merged: Dict[str, Any] = dict(body) if isinstance(body, dict) else {}
    merged.update(params or {})
    return normalize_body(merged)


def load_body(body_json: str) -> Any:
    """Parse ``--body-json``; raises ``ValueError`` so each layer can report its own code."""
    text = str(body_json or "").strip()
    if not text:
        return None
    return json.loads(text)