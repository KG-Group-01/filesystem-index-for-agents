"""Deterministic filename and relative-path matching over indexed metadata."""

from posixpath import splitext
from unicodedata import normalize


# Score orders matches. Confidence describes the matching rule's strength;
# it is not a measured probability that a file is the user's intended answer.
_RULES = {
    "exact_path": (100, 1.0, "完整相对路径匹配"),
    "exact_name": (90, 0.95, "文件名完全匹配"),
    "exact_stem": (80, 0.90, "去掉最后一个扩展名后，文件名完全匹配"),
    "name_substring": (70, 0.75, "文件名包含完整查询文本"),
    "path_substring": (60, 0.65, "相对路径包含完整查询文本"),
    "all_terms": (50, 0.60, "相对路径包含全部查询词"),
}


def _normalize(text):
    return normalize("NFKC", text).casefold().replace("\\", "/")


def _match(path, query, terms):
    name = path.rsplit("/", 1)[-1]
    if query == path:
        return "exact_path"
    if query == name:
        return "exact_name"
    if query == splitext(name)[0]:
        return "exact_stem"
    if query in name:
        return "name_substring"
    if query in path:
        return "path_substring"
    if len(terms) > 1 and all(term in path for term in terms):
        return "all_terms"
    return None


def rank_files(rows, query):
    """Return ranked path matches, retaining the original row for live validation.

    Exact and substring rules compare NFKC/casefolded text and slash-normalized
    paths. Separate whitespace-delimited terms may match anywhere in one path.
    For equal scores a literal exact match comes first, followed by original
    path and file ID ordering. Aliases remain separate.
    """
    if not isinstance(query, str) or len(query) > 512 or "\0" in query:
        raise ValueError("query must be a string of at most 512 characters without NUL")
    literal_query = query.strip().replace("\\", "/")
    query = _normalize(query).strip()
    terms = query.split()
    if not terms or len(terms) > 32:
        raise ValueError("query must contain 1 to 32 nonempty search terms")

    hits = []
    for row in rows:
        kind = _match(_normalize(row["path"]), query, terms)
        if kind:
            score, confidence, why = _RULES[kind]
            hits.append({"row": row, "score": score, "confidence": confidence,
                         "why": why, "match_kind": kind})
    def order(hit):
        path = hit["row"]["path"]
        kind = hit["match_kind"]
        literal_match = False
        if kind == "exact_path":
            literal_match = path.replace("\\", "/") == literal_query
        elif kind in ("exact_name", "exact_stem"):
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            literal_match = (name if kind == "exact_name" else splitext(name)[0]) == literal_query
        return -hit["score"], not literal_match, path, hit["row"]["file_id"]

    hits.sort(key=order)
    return hits
