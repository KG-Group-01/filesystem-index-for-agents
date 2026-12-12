"""Descriptor-relative file access for macOS and other POSIX systems."""

from contextlib import contextmanager, ExitStack
import os
from pathlib import Path


DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


@contextmanager
def open_directory(parent, name):
    fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_root(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("the authorized root must be absolute")
    fd = os.open(path.anchor, DIRECTORY_FLAGS)
    try:
        with ExitStack() as chain:
            current = fd
            for part in path.parts[1:]:
                current = chain.enter_context(open_directory(current, part))
            yield current
    finally:
        os.close(fd)


def stat_directory(directory):
    return os.fstat(directory)


def stat_child(directory, name):
    return os.stat(name, dir_fd=directory, follow_symlinks=False)


def stat_entry(directory, name, listed):
    return listed.stat(follow_symlinks=False)


def iter_entries(directory):
    with os.scandir(directory) as entries:
        for entry in entries:
            # The scanner applies exclusions before inspecting the entry.
            yield entry.name, entry


def open_file(directory, name):
    return os.fdopen(os.open(name, FILE_FLAGS, dir_fd=directory), "rb")


def stat_file(stream):
    return os.fstat(stream.fileno())
