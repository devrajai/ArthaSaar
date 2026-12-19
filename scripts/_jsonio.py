#!/usr/bin/env python3
"""
_jsonio.py - JSON likhne ka ek hi tareeka, surrogate-safe.

KYUN YEH FILE HAI. Yeh galti teen baar hui: transcripts ke filenames mein emoji aur Devanagari aise
bytes ke saath aaye jo Python mein surrogate pair ban gaye, aur json.dumps ne poora file refuse kar
diya - do ya teen characters ke liye, ek filename mein, jabki content theek tha.

Har script mein alag cleaner copy karna wahi galti dobara karne ka tareeka hai. Toh ek jagah.
"""

from __future__ import annotations

import json
from pathlib import Path


def clean(o):
    """Drop bytes that cannot be encoded. A filename is a label, not content."""
    if isinstance(o, str):
        return o.encode("utf-8", "ignore").decode("utf-8", "ignore")
    if isinstance(o, dict):
        return {clean(k): clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(x) for x in o]
    if isinstance(o, tuple):
        return tuple(clean(x) for x in o)
    return o


def write(path, obj, compact=True):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(clean(obj), ensure_ascii=False,
                      separators=(",", ":") if compact else None,
                      indent=None if compact else 2)
    p.write_text(data, encoding="utf-8")
    return p
