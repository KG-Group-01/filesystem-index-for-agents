"""Identifiers and relation types specified in schema.md."""

import hashlib
import json
import re
import unicodedata
from uuid import UUID


ID_PATTERNS = {
    "file": re.compile(r"f:[a-f0-9]{16}"),
    "directory": re.compile(r"d:[a-f0-9]{12}"),
    "work": re.compile(r"w:[a-f0-9]{12}"),
    "project": re.compile(r"p:[a-f0-9]{8}"),
    "file_class": re.compile(r"c:[0-9]{4}"),
    "session": re.compile(r"s:[0-9]{6}"),
}

RELATIONS = {
    "CONTAINS": (
        {"directory"}, {"directory", "file"}, {"filesystem"}
    ),
    "NEXT_VERSION": (
        {"file"}, {"file"}, {"filename", "mtime", "content", "manual"}
    ),
    "IN_WORK": (
        {"file"}, {"work"}, {"filename", "content", "manual"}
    ),
    "IN_PROJECT": (
        {"file", "work"}, {"project"}, {"path", "content", "manual"}
    ),
    "IN_CLASS": (
        {"file", "work"}, {"file_class"}, {"extension", "path", "content", "manual"}
    ),
    "SIMILAR_TO": (
        {"file"}, {"file"}, {"filename", "content", "manual"}
    ),
    "REFERENCES": (
        {"file"}, {"file"}, {"content", "manual"}
    ),
    "ACCESSED_IN": (
        {"file"}, {"session"}, {"event", "manual"}
    ),
}


def directory_id(path):
    return "d:" + hashlib.sha1(path.encode("utf-8")).hexdigest()[:12]


def work_id(family_name):
    name = unicodedata.normalize("NFC", family_name.strip())
    if not name:
        raise ValueError("family name is empty")
    return "w:" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]


def project_id(value):
    return "p:" + UUID(str(value)).hex[:8]


def _sequence_id(prefix, number, width):
    if type(number) is not int or not 0 <= number < 10**width:
        raise ValueError(f"{prefix} sequence must fit in {width} digits")
    return f"{prefix}:{number:0{width}d}"


def class_id(number):
    return _sequence_id("c", number, 4)


def session_id(number):
    return _sequence_id("s", number, 6)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def valid_id(node_type, value):
    return (
        isinstance(value, str) and node_type in ID_PATTERNS
        and ID_PATTERNS[node_type].fullmatch(value) is not None
    )
