"""Bounded UTF-8 previews of indexed files, without parsing or executing them."""

import codecs
import os
from pathlib import PurePosixPath

from .scope import ScopeError, file_signature


MAX_BYTES = 65536
MAX_CHARS = 16000
TEXT_SUFFIXES = frozenset({
    '.txt', '.md', '.markdown', '.rst', '.csv', '.tsv', '.json', '.jsonl',
    '.ndjson', '.ipynb', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf',
    '.log', '.py', '.pyi', '.r', '.jl', '.js', '.jsx', '.ts', '.tsx',
    '.html', '.htm', '.css', '.scss', '.xml', '.svg', '.tex', '.bib',
    '.sh', '.bash', '.zsh', '.ps1', '.bat', '.cmd', '.sql', '.c', '.h',
    '.cpp', '.hpp', '.cc', '.java', '.go', '.rs', '.rb', '.php', '.swift',
    '.kt', '.m', '.cmake', '.gradle', '.properties', '.env', '.gitignore',
    '.gitattributes', '.editorconfig', '.dockerfile', '.lock', '.srt', '.vtt',
})
_BINARY_HEADERS = (
    b'%PDF-', b'PK\x03\x04', b'PK\x05\x06', b'\x89PNG\r\n\x1a\n',
    b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'\x1f\x8b', b'\x7fELF',
    b'SQLite format 3\x00', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1',
)


def validate_limits(max_bytes, max_chars):
    for name, value, maximum in (
        ('max_bytes', max_bytes, MAX_BYTES), ('max_chars', max_chars, MAX_CHARS)
    ):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError(f'{name} must be an integer from 1 to {maximum}')


def _unsupported(code, message, bytes_read):
    return {'error': {'code': code, 'message': message}, 'bytes_read': bytes_read}


def _decode(path, raw, file_size, max_chars):
    if PurePosixPath(path).suffix.casefold() not in TEXT_SUFFIXES | {''}:
        return _unsupported('unsupported_format', 'only plain-text formats are supported', len(raw))
    if any(raw.startswith(header) for header in _BINARY_HEADERS):
        return _unsupported('unsupported_format', 'the prefix identifies a binary format', len(raw))
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE,
                       codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return _unsupported('unsupported_encoding', 'only UTF-8 text is supported', len(raw))
    byte_limited = len(raw) < file_size
    try:
        # An incomplete final code point is allowed only at a budget boundary,
        # never at the actual EOF. UTF-8 BOM is removed without lossy replacement.
        decoder = codecs.getincrementaldecoder('utf-8')(errors='strict')
        text = decoder.decode(raw, final=not byte_limited).removeprefix('\ufeff')
    except UnicodeDecodeError:
        return _unsupported('unsupported_encoding', 'the prefix is not valid UTF-8 text', len(raw))
    if any((ord(char) < 32 and char not in '\t\n\r\f') or 127 <= ord(char) <= 159
           for char in text):
        return _unsupported('unsupported_format', 'the prefix contains non-text control characters', len(raw))
    reasons = ['byte_limit'] if byte_limited else []
    if len(text) > max_chars:
        reasons.append('character_limit')
    return {'text': text[:max_chars],
            'encoding': 'utf-8-sig' if raw.startswith(codecs.BOM_UTF8) else 'utf-8',
            'bytes_read': len(raw), 'truncation_reasons': reasons}


def read_prefix(scope, root_fd, path, signature, digest, max_bytes, max_chars):
    """Read a verified prefix with a hard application-level source-byte bound.

    Strict metadata checking deliberately avoids the legacy opener's potentially
    unbounded content rehash. No buffered read is performed on the fresh stream.
    Filesystem/kernel caching and storage block sizes are outside this budget.
    """
    with scope.open_indexed_file(root_fd, path, signature, digest,
                                 require_exact_signature=True) as stream:
        if file_signature(scope.stat_file(stream)) != signature:
            raise ScopeError('file changed before reading; scan again')
        supported = PurePosixPath(path).suffix.casefold() in TEXT_SUFFIXES | {''}
        wanted = min(max_bytes, signature[2]) if supported else 0
        raw = bytearray()
        while len(raw) < wanted:
            chunk = os.read(stream.fileno(), wanted - len(raw))
            if not chunk:
                raise ScopeError('file ended unexpectedly during reading; scan again')
            raw.extend(chunk)
        if file_signature(scope.stat_file(stream)) != signature:
            raise ScopeError('file changed during reading; scan again')
        # Verify the held file still corresponds to the authorized root/path.
        # This also catches a POSIX rename/replacement while the handle is open.
        with scope.open_root() as current_root:
            if file_signature(scope.lstat(current_root, path)) != signature:
                raise ScopeError('indexed path changed during reading; scan again')
    return _decode(path, bytes(raw), signature[2], max_chars)
