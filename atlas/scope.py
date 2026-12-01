"""An operator-authorized local directory, accessed without following symlinks."""

from contextlib import contextmanager
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import re
import stat


class ScopeError(PermissionError):
    """A path falls outside the index's authorization or is no longer safe."""


DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
DEFAULT_EXCLUDES = (".git", ".DS_Store")
_DRIVE = re.compile(r"^[A-Za-z]:")


def file_signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class Scope:
    def __init__(self, root, device, inode, excludes):
        self.root = Path(root)
        self.identity = (device, inode)
        self.excludes = tuple(excludes)

        self.component_rules = tuple(rule for rule in excludes if "/" not in rule)
        self.path_rules = tuple(rule for rule in excludes if "/" in rule)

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
            or any(fnmatchcase(part, rule) for part in parts for rule in self.component_rules)
            or any(
                fnmatchcase("/".join(parts[:end]), rule)
                for rule in self.path_rules for end in range(1, len(parts) + 1)
            )
        ):
            raise ScopeError("path is outside the authorized scope")
        return parts

    @contextmanager
    def open_root(self):
        # The stored path is canonical. Refuse a symlink in any of its components.
        fd = os.open("/", DIRECTORY_FLAGS)
        try:
            try:
                for part in self.root.parts[1:]:
                    child = os.open(part, DIRECTORY_FLAGS, dir_fd=fd)
                    os.close(fd)
                    fd = child
                info = os.fstat(fd)
                if (info.st_dev, info.st_ino) != self.identity:
                    raise ScopeError("authorized root identity changed")
            except OSError as error:
                raise ScopeError("authorized root is unavailable or has changed") from error
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def parent_fd(self, root_fd, parts):
        fd = os.dup(root_fd)
        try:
            for part in parts:
                child = os.open(part, DIRECTORY_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd
        finally:
            os.close(fd)

    def lstat(self, root_fd, path):
        parts = self.parts(path)
        if not parts:
            return os.fstat(root_fd)
        with self.parent_fd(root_fd, parts[:-1]) as parent:
            return os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)

    def open_indexed_file(self, root_fd, path, signature, digest):
        parts = self.parts(path)
        if not parts:
            raise ScopeError("path does not name a file")
        with self.parent_fd(root_fd, parts[:-1]) as parent:
            fd = os.open(parts[-1], FILE_FLAGS, dir_fd=parent)
        stream = os.fdopen(fd, "rb")
        try:
            info = os.fstat(stream.fileno())
            current = file_signature(info)
            if not stat.S_ISREG(info.st_mode) or current[:-1] != signature[:-1]:
                raise ScopeError("file changed since the last scan")
            if current != signature:
                # Filesystems can change ctime for metadata edits without editing bytes.
                if hashlib.file_digest(stream, "sha1").hexdigest() != digest:
                    raise ScopeError("file content changed since the last scan")
                if file_signature(os.fstat(stream.fileno())) != current:
                    raise ScopeError("file changed during verification")
                stream.seek(0)
            return stream
        except BaseException:
            stream.close()
            raise
