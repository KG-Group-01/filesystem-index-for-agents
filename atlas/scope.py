"""An operator-authorized local directory, accessed without following symlinks."""

from contextlib import contextmanager, ExitStack
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import re
import stat

if os.name == "nt":
    from . import fs_windows as filesystem
else:
    from . import fs_posix as filesystem


class ScopeError(PermissionError):
    """A path falls outside the index's authorization or is no longer safe."""


DEFAULT_EXCLUDES = (".git", ".DS_Store")
_DRIVE = re.compile(r"^[A-Za-z]:")
_WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


def _storage_integer(value):
    """SQLite's INTEGER is signed 64-bit; retain wider OS IDs as BLOBs."""
    value = int(value)
    if -(1 << 63) <= value < (1 << 63):
        return value
    return b"atlas-int:" + str(value).encode("ascii")


def file_identity(info):
    return _storage_integer(info.st_dev), _storage_integer(info.st_ino)


def file_signature(info):
    return (*file_identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def inspect_root(path):
    """Collect the identity through the same safe opener used for later reads."""
    with filesystem.open_root(path) as directory:
        return filesystem.stat_directory(directory)


class Scope:
    def __init__(self, root, device, inode, excludes):
        self.root = Path(root)
        self.identity = (device, inode)
        self.excludes = tuple(excludes)

        self.component_rules = tuple(rule for rule in excludes if "/" not in rule)
        self.path_rules = tuple(rule for rule in excludes if "/" in rule)

    @staticmethod
    def _matches(value, rule):
        if os.name == "nt":
            value, rule = value.casefold(), rule.casefold()
        return fnmatchcase(value, rule)

    def parts(self, path):
        if not isinstance(path, str) or not path or "\x00" in path:
            raise ScopeError("expected a nonempty relative path")
        if path == ".":
            return []
        parts = path.split("/")
        if (
            _DRIVE.match(path)
            or "\\" in path
            or any(part in ("", ".", "..") for part in parts)
            or (os.name == "nt" and any(
                ":" in part or part.endswith((".", " "))
                or part.split(".", 1)[0].upper() in _WINDOWS_DEVICES
                for part in parts
            ))
            or any(self._matches(part, rule) for part in parts for rule in self.component_rules)
            or any(
                self._matches("/".join(parts[:end]), rule)
                for rule in self.path_rules for end in range(1, len(parts) + 1)
            )
        ):
            raise ScopeError("path is outside the authorized scope")
        return parts

    @contextmanager
    def open_root(self):
        with ExitStack() as chain:
            try:
                directory = chain.enter_context(filesystem.open_root(self.root))
                if file_identity(filesystem.stat_directory(directory)) != self.identity:
                    raise ScopeError("authorized root identity changed")
            except OSError as error:
                raise ScopeError("authorized root is unavailable or has changed") from error
            yield directory

    @contextmanager
    def parent_fd(self, root_fd, parts):
        with ExitStack() as chain:
            parent = root_fd
            for part in parts:
                parent = chain.enter_context(filesystem.open_directory(parent, part))
            yield parent

    open_directory = staticmethod(filesystem.open_directory)
    stat_directory = staticmethod(filesystem.stat_directory)
    stat_entry = staticmethod(filesystem.stat_entry)
    iter_entries = staticmethod(filesystem.iter_entries)
    open_child_file = staticmethod(filesystem.open_file)
    stat_file = staticmethod(filesystem.stat_file)

    def lstat(self, root_fd, path):
        parts = self.parts(path)
        if not parts:
            return filesystem.stat_directory(root_fd)
        with self.parent_fd(root_fd, parts[:-1]) as parent:
            return filesystem.stat_child(parent, parts[-1])

    def open_indexed_file(self, root_fd, path, signature, digest, *, require_exact_signature=False):
        parts = self.parts(path)
        if not parts:
            raise ScopeError("path does not name a file")
        with self.parent_fd(root_fd, parts[:-1]) as parent:
            stream = filesystem.open_file(parent, parts[-1])
        try:
            info = filesystem.stat_file(stream)
            current = file_signature(info)
            if not stat.S_ISREG(info.st_mode) or current[:-1] != signature[:-1]:
                raise ScopeError("file changed since the last scan")
            if current != signature:
                if require_exact_signature:
                    raise ScopeError("file metadata changed; scan again before bounded reading")
                # Filesystems can change ctime for metadata edits without editing bytes.
                if hashlib.file_digest(stream, "sha1").hexdigest() != digest:
                    raise ScopeError("file content changed since the last scan")
                if file_signature(filesystem.stat_file(stream)) != current:
                    raise ScopeError("file changed during verification")
                stream.seek(0)
            return stream
        except BaseException:
            stream.close()
            raise
