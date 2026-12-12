"""Handle-relative, read-only filesystem access for the native Windows backend."""

import ctypes as ct
from ctypes import wintypes as wt
from contextlib import contextmanager, ExitStack
import errno
import msvcrt
import os
from pathlib import PureWindowsPath
import re
import stat
import struct
from typing import NamedTuple


class _Stat(NamedTuple):
    st_mode: int
    st_dev: int
    st_ino: int
    st_size: int
    st_mtime_ns: int
    st_ctime_ns: int


class _UnicodeString(ct.Structure):
    _fields_ = [("length", wt.USHORT), ("maximum_length", wt.USHORT),
                ("buffer", ct.c_void_p)]


class _ObjectAttributes(ct.Structure):
    _fields_ = [("length", wt.ULONG), ("root", wt.HANDLE),
                ("name", ct.POINTER(_UnicodeString)), ("attributes", wt.ULONG),
                ("security_descriptor", ct.c_void_p), ("security_qos", ct.c_void_p)]


class _IoStatus(ct.Structure):
    # The first native field is a union of NTSTATUS and a pointer.
    _fields_ = [("status_or_pointer", ct.c_void_p), ("information", ct.c_size_t)]


class _BasicInfo(ct.Structure):
    _fields_ = [("creation", ct.c_int64), ("access", ct.c_int64),
                ("write", ct.c_int64), ("change", ct.c_int64),
                ("attributes", wt.DWORD)]


class _StandardInfo(ct.Structure):
    _fields_ = [("allocation", ct.c_int64), ("size", ct.c_int64),
                ("links", wt.DWORD), ("delete_pending", ct.c_ubyte),
                ("directory", ct.c_ubyte)]


class _IdInfo(ct.Structure):
    _fields_ = [("volume", ct.c_uint64), ("file_id", ct.c_ubyte * 16)]


_kernel = ct.WinDLL("kernel32", use_last_error=True)
_nt = ct.WinDLL("ntdll")

_create_file = _kernel.CreateFileW
_create_file.argtypes = (wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p, wt.DWORD,
                         wt.DWORD, wt.HANDLE)
_create_file.restype = wt.HANDLE
_close = _kernel.CloseHandle
_close.argtypes = (wt.HANDLE,)
_close.restype = wt.BOOL
_drive_type = _kernel.GetDriveTypeW
_drive_type.argtypes = (wt.LPCWSTR,)
_drive_type.restype = wt.UINT
_final_name = _kernel.GetFinalPathNameByHandleW
_final_name.argtypes = (wt.HANDLE, wt.LPWSTR, wt.DWORD, wt.DWORD)
_final_name.restype = wt.DWORD
_info = _kernel.GetFileInformationByHandleEx
_info.argtypes = (wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD)
_info.restype = wt.BOOL

_nt_open = _nt.NtCreateFile
_nt_open.argtypes = (
    ct.POINTER(wt.HANDLE), wt.DWORD, ct.POINTER(_ObjectAttributes), ct.POINTER(_IoStatus),
    ct.c_void_p, wt.ULONG, wt.ULONG, wt.ULONG, wt.ULONG, ct.c_void_p, wt.ULONG,
)
_nt_open.restype = wt.LONG
_win_error = _nt.RtlNtStatusToDosError
_win_error.argtypes = (wt.LONG,)
_win_error.restype = wt.ULONG

_READ_ATTRIBUTES = 0x80
_READ_DATA = 0x1  # The same access bit means LIST_DIRECTORY for a directory.
_TRAVERSE = 0x20
_SYNCHRONIZE = 0x100000
_SHARE_READ = 0x1
_OBJ_DONT_REPARSE = 0x1000
_NT_FILE_OPEN = 1  # Open an existing object; never create one.
_NT_SYNCHRONOUS = 0x20
_OPEN_REPARSE_POINT = 0x200000
_BACKUP_SEMANTICS = 0x2000000
_INVALID_HANDLE = ct.c_void_p(-1).value
_FILE_BASIC_INFO = 0
_FILE_STANDARD_INFO = 1
_FILE_ID_INFO = 18
_FILE_ID_EXTD_DIR_INFO = 19
_FILE_ID_EXTD_DIR_RESTART_INFO = 20
_REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT
_DIRECTORY = stat.FILE_ATTRIBUTE_DIRECTORY
_DEVICE = stat.FILE_ATTRIBUTE_DEVICE
_WINDOWS_EPOCH_TICKS = 116444736000000000
# FILE_ID_EXTD_DIR_INFO through FileId[16], followed by an unpadded UTF-16 name.
_DIR_RECORD = struct.Struct("<IIqqqqqqIIII16s")


def _component(name):
    if not isinstance(name, str) or not name or name in (".", "..") or any(
        char in name for char in ("\\", "/", ":", "\0")
    ):
        raise PermissionError("expected one ordinary relative path component")
    return name


def _get_info(handle, info_class, result_type):
    result = result_type()
    if not _info(handle, info_class, ct.byref(result), ct.sizeof(result)):
        raise ct.WinError(ct.get_last_error())
    return result


def _mode(attributes):
    if attributes & _REPARSE:
        return stat.S_IFLNK
    if attributes & _DEVICE:
        return stat.S_IFCHR
    return stat.S_IFDIR if attributes & _DIRECTORY else stat.S_IFREG


def _unix_ns(ticks):
    return (ticks - _WINDOWS_EPOCH_TICKS) * 100


def _stat(handle):
    basic = _get_info(handle, _FILE_BASIC_INFO, _BasicInfo)
    mode = _mode(basic.attributes)
    if mode not in (stat.S_IFDIR, stat.S_IFREG):
        raise PermissionError("links, reparse points and special files are outside the scope")
    identity = _get_info(handle, _FILE_ID_INFO, _IdInfo)
    standard = _get_info(handle, _FILE_STANDARD_INFO, _StandardInfo)
    return _Stat(mode, identity.volume, int.from_bytes(identity.file_id, "little"),
                 standard.size, _unix_ns(basic.write), _unix_ns(basic.change))


def _require_kind(handle, kind):
    """Check the object actually opened, while its handle is still held."""
    mode = _mode(_get_info(handle, _FILE_BASIC_INFO, _BasicInfo).attributes)
    if mode not in (stat.S_IFDIR, stat.S_IFREG):
        raise PermissionError("links, reparse points and special files are outside the scope")
    if kind == stat.S_IFDIR and mode != kind:
        raise NotADirectoryError("expected an indexed directory")
    if kind == stat.S_IFREG and mode != kind:
        raise IsADirectoryError("expected an indexed regular file")


def _relative_handle(parent, name, access, kind=None):
    # NtCreateFile with a RootDirectory interprets the one component relative to the
    # already opened parent. OPEN_REPARSE_POINT opens the entry itself for inspection.
    raw_name = _component(name).encode("utf-16-le", "surrogatepass")
    if len(raw_name) > 0xfffe:
        raise OSError(errno.ENAMETOOLONG, "component exceeds NT Unicode string length")
    _require_kind(parent, stat.S_IFDIR)
    buffer = ct.create_string_buffer(raw_name)
    string = _UnicodeString(len(raw_name), len(raw_name), ct.cast(buffer, ct.c_void_p))
    # Refuse namespace reparses and preserve distinct names in case-sensitive directories.
    attrs = _ObjectAttributes(ct.sizeof(_ObjectAttributes), parent, ct.pointer(string),
                              _OBJ_DONT_REPARSE, None, None)
    result = wt.HANDLE()
    # Retained ancestor handles disallow renames. A returned file stream also
    # denies writers for the lifetime of the checked object and its contents.
    status = _nt_open(ct.byref(result), access | _READ_ATTRIBUTES | _SYNCHRONIZE,
                      ct.byref(attrs), ct.byref(_IoStatus()), None, 0, _SHARE_READ,
                      _NT_FILE_OPEN, _OPEN_REPARSE_POINT | _NT_SYNCHRONOUS, None, 0)
    if status < 0:
        if status & 0xffffffff == 0xC000050B:  # STATUS_REPARSE_POINT_ENCOUNTERED
            raise PermissionError("reparse point in filesystem path")
        raise ct.WinError(_win_error(status))
    try:
        _require_kind(parent, stat.S_IFDIR)
        _require_kind(result.value, kind)
        return result.value
    except BaseException:
        _close(result)
        raise


@contextmanager
def open_directory(parent, name):
    handle = _relative_handle(parent, name, _READ_DATA | _TRAVERSE, stat.S_IFDIR)
    try:
        yield handle
    finally:
        _close(handle)


def _split_root(path):
    text = os.fspath(path).replace("/", "\\")
    if text.startswith("\\\\?\\") and re.match(r"^[A-Za-z]:\\", text[4:]):
        text = text[4:]
    root = PureWindowsPath(text)
    if not root.is_absolute() or not re.fullmatch(r"[A-Za-z]:", root.drive):
        raise PermissionError("expected an absolute local drive path")
    if _drive_type(root.anchor) not in (2, 3, 5, 6):  # removable, fixed, CD-ROM, RAM
        raise PermissionError("a local filesystem drive is required")
    return "\\\\?\\" + root.anchor, root.parts[1:]


@contextmanager
def open_root(path):
    anchor, parts = _split_root(path)
    access = _READ_ATTRIBUTES | _TRAVERSE | _SYNCHRONIZE
    if not parts:
        access |= _READ_DATA
    handle = _create_file(anchor, access, _SHARE_READ, None, 3,  # OPEN_EXISTING
                          _BACKUP_SEMANTICS | _OPEN_REPARSE_POINT, None)
    if handle == _INVALID_HANDLE:
        raise ct.WinError(ct.get_last_error())
    with ExitStack() as stack:
        stack.callback(_close, handle)
        _require_kind(handle, stat.S_IFDIR)
        # A substituted drive letter can designate a subdirectory, whose ancestors
        # we never opened. Only start traversal at the actual local volume root.
        volume_path = ct.create_unicode_buffer(64)
        length = _final_name(handle, volume_path, len(volume_path), 1)  # VOLUME_NAME_GUID
        if not length:
            raise ct.WinError(ct.get_last_error())
        if length >= len(volume_path) or not re.fullmatch(
            r"\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\?", volume_path.value, re.IGNORECASE
        ):
            raise PermissionError("drive must identify a local volume root")
        for index, name in enumerate(parts):
            access = _TRAVERSE | (_READ_DATA if index == len(parts) - 1 else 0)
            handle = _relative_handle(handle, name, access, stat.S_IFDIR)
            stack.callback(_close, handle)
        yield handle


def stat_directory(directory):
    return _stat(directory)


def stat_child(parent, name):
    handle = _relative_handle(parent, name, 0)
    try:
        return _stat(handle)
    finally:
        _close(handle)


def stat_entry(parent, name, listed):
    """Read the current signature after the caller has checked its exclusion rules.

    NTFS directory entries for a hard link can retain the old size and times
    after a write through another name. Use the opened object's metadata for
    incremental scanning, but verify that it is the entry enumerated earlier.
    """
    if not stat.S_ISREG(listed.st_mode):
        return listed
    actual = stat_child(parent, name)
    if (actual.st_mode, actual.st_dev, actual.st_ino) != (
        listed.st_mode, listed.st_dev, listed.st_ino
    ):
        raise OSError("file changed during scan")
    return actual


def iter_entries(directory):
    """Enumerate the held directory, using its filesystem's full 128-bit file IDs."""
    volume = _get_info(directory, _FILE_ID_INFO, _IdInfo).volume
    buffer = ct.create_string_buffer(64 * 1024)
    info_class = _FILE_ID_EXTD_DIR_RESTART_INFO
    while True:
        if not _info(directory, info_class, buffer, len(buffer)):
            error = ct.get_last_error()
            if error == 18:  # ERROR_NO_MORE_FILES
                return
            raise ct.WinError(error)
        info_class = _FILE_ID_EXTD_DIR_INFO
        offset = 0
        while True:
            if offset + _DIR_RECORD.size > len(buffer):
                raise OSError("invalid directory record header")
            (advance, _, _, _, write, change, size, _, attrs, name_len, _, _,
             file_id) = _DIR_RECORD.unpack_from(buffer, offset)
            start = offset + _DIR_RECORD.size
            end = start + name_len
            if name_len % 2 or end > len(buffer) or (advance and offset + advance < end):
                raise OSError("invalid directory record length")
            name = buffer[start:end].decode("utf-16-le", "surrogatepass")
            if name not in (".", ".."):
                yield name, _Stat(_mode(attrs), volume, int.from_bytes(file_id, "little"),
                                  size, _unix_ns(write), _unix_ns(change))
            if not advance:
                break
            offset += advance


def open_file(parent, name):
    handle = _relative_handle(parent, name, _READ_DATA, stat.S_IFREG)
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _close(handle)
        raise
    try:
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def stat_file(stream):
    return _stat(msvcrt.get_osfhandle(stream.fileno()))
