#!/usr/bin/env python3
"""Production public trust-anchor IO. No private keys, env path overrides or UI.

Windows uses an OS Known Folder and handle-bound native owner/DACL inspection;
POSIX uses root-owned, non-writable path components. Installation is an explicit
administrator action, not called by release verification.
"""

from __future__ import annotations
import ctypes as C
import hashlib
import json
from pathlib import Path, PureWindowsPath
import stat
import sys

TRUSTED_SIDS = {
    "S-1-5-18",
    "S-1-5-32-544",
    "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",
}
# Data, EA, attributes, deletion and security mutation; ignore SYNCHRONIZE/read.
MUTATION = 0x10000000 | 0x40000000 | 0x000D0156


def check_acl(owner: str, aces: list[dict] | None, *, ancestor: bool = False) -> None:
    if owner not in TRUSTED_SIDS or aces is None:
        raise ValueError(
            "trust anchor requires a system/Administrators/TrustedInstaller owner and a non-null DACL"
        )
    for ace in aces:
        if ace["type"] not in (0, 1):
            raise ValueError(
                "unsupported conditional/object ACE in trust path; inspect explicitly"
            )
        if ace["flags"] & 0x08:  # INHERIT_ONLY does not apply to this object.
            continue
        mask = MUTATION & ~0x6 if ancestor else MUTATION
        if ace["type"] == 0 and ace["sid"] not in TRUSTED_SIDS and ace["mask"] & mask:
            raise ValueError("trust path grants mutation to a non-administrator SID")


def windows_directory() -> Path:
    if sys.platform != "win32":
        raise ValueError("Windows Known Folder API is only available on Windows")
    from ctypes import wintypes as W

    # FOLDERID_ProgramFilesX64, not environment-controlled ProgramData/ProgramFiles.
    import uuid

    guid = (C.c_ubyte * 16).from_buffer_copy(
        uuid.UUID("6d809377-6af0-444b-8957-a3773f02200e").bytes_le
    )
    shell = C.WinDLL("shell32", use_last_error=True)
    shell.SHGetKnownFolderPath.argtypes = [
        C.c_void_p,
        W.DWORD,
        W.HANDLE,
        C.POINTER(C.c_void_p),
    ]
    shell.SHGetKnownFolderPath.restype = C.c_long
    ptr = C.c_void_p()
    result = shell.SHGetKnownFolderPath(C.byref(guid), 0, None, C.byref(ptr))
    if result != 0:
        raise ValueError(
            f"cannot resolve protected Program Files Known Folder: {result}"
        )
    try:
        return Path(C.wstring_at(ptr)) / "UI Quality OS"
    finally:
        ole = C.WinDLL("ole32")
        ole.CoTaskMemFree.argtypes = [C.c_void_p]
        ole.CoTaskMemFree(ptr)


def windows_standard_token() -> None:
    from ctypes import wintypes as W

    k = C.WinDLL("kernel32", use_last_error=True)
    a = C.WinDLL("advapi32", use_last_error=True)
    k.GetCurrentProcess.restype = W.HANDLE
    k.CloseHandle.argtypes = [W.HANDLE]
    a.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
    a.GetTokenInformation.argtypes = [
        W.HANDLE,
        C.c_int,
        C.c_void_p,
        W.DWORD,
        C.POINTER(W.DWORD),
    ]
    token, elevation, size = W.HANDLE(), W.DWORD(), W.DWORD()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 8, C.byref(token)):
        raise ValueError("cannot verify caller token elevation")
    try:
        if (
            not a.GetTokenInformation(
                token, 20, C.byref(elevation), C.sizeof(elevation), C.byref(size)
            )
            or elevation.value
        ):
            raise ValueError(
                "run production release verification as a standard user, separate from the elevated owner authority"
            )
    finally:
        k.CloseHandle(token)


def system_directory() -> Path:
    if sys.platform == "win32":
        return windows_directory()
    if sys.platform == "darwin":
        return Path("/Library/Application Support/UI Quality OS")
    if sys.platform.startswith("linux"):
        return Path("/etc/ui-quality-os")
    raise ValueError("no production UIOS trust anchor on this platform")


def windows_read_protected(path: Path) -> bytes:
    """Hold every component open without delete-sharing, check ACLs on handles,
    and read the final file through the same handle. Reject UNC/ADS/reparse paths.
    """
    from ctypes import wintypes as W

    p = PureWindowsPath(str(path))
    if (
        not p.is_absolute()
        or not p.drive
        or p.drive.startswith("\\\\")
        or any(":" in s for s in p.parts[1:])
    ):
        raise ValueError("trust anchor must be a local drive path, not UNC or ADS")
    k, a = (
        C.WinDLL("kernel32", use_last_error=True),
        C.WinDLL("advapi32", use_last_error=True),
    )
    k.CreateFileW.argtypes = [
        W.LPCWSTR,
        W.DWORD,
        W.DWORD,
        C.c_void_p,
        W.DWORD,
        W.DWORD,
        W.HANDLE,
    ]
    k.CreateFileW.restype = W.HANDLE
    k.CloseHandle.argtypes = [W.HANDLE]
    k.CloseHandle.restype = W.BOOL
    k.GetFileInformationByHandleEx.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]
    k.GetFileInformationByHandleEx.restype = W.BOOL
    k.ReadFile.argtypes = [
        W.HANDLE,
        C.c_void_p,
        W.DWORD,
        C.POINTER(W.DWORD),
        C.c_void_p,
    ]
    k.ReadFile.restype = W.BOOL
    k.LocalFree.argtypes = [C.c_void_p]
    k.LocalFree.restype = C.c_void_p
    a.GetSecurityInfo.argtypes = [
        W.HANDLE,
        C.c_int,
        W.DWORD,
        C.POINTER(C.c_void_p),
        C.c_void_p,
        C.POINTER(C.c_void_p),
        C.c_void_p,
        C.POINTER(C.c_void_p),
    ]
    a.GetSecurityInfo.restype = W.DWORD
    a.ConvertSidToStringSidW.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
    a.ConvertSidToStringSidW.restype = W.BOOL
    a.GetAce.argtypes = [C.c_void_p, W.DWORD, C.POINTER(C.c_void_p)]
    a.GetAce.restype = W.BOOL

    class ACL(C.Structure):
        _fields_ = [
            ("revision", C.c_ubyte),
            ("sbz", C.c_ubyte),
            ("size", W.WORD),
            ("count", W.WORD),
            ("sbz2", W.WORD),
        ]

    class ACE(C.Structure):
        _fields_ = [
            ("type", C.c_ubyte),
            ("flags", C.c_ubyte),
            ("size", W.WORD),
            ("mask", W.DWORD),
        ]

    class Tag(C.Structure):
        _fields_ = [("attributes", W.DWORD), ("tag", W.DWORD)]

    def sid_string(ptr):
        text = C.c_void_p()
        if not a.ConvertSidToStringSidW(ptr, C.byref(text)):
            raise ValueError("invalid SID in trust path")
        try:
            return C.wstring_at(text)
        finally:
            k.LocalFree(text)

    handles = []
    try:
        components = [p.parents[i] for i in range(len(p.parents) - 1, -1, -1)] + [p]
        for index, component in enumerate(components):
            final = index == len(components) - 1
            handle = k.CreateFileW(
                str(component),
                0x00020080 | (0x80000000 if final else 0),
                3,
                None,
                3,
                0x00200000 | 0x02000000,
                None,
            )
            if handle == C.c_void_p(-1).value:
                raise ValueError(
                    f"cannot open protected trust component: {component}, WinError={C.get_last_error()}"
                )
            handles.append(handle)
            tag = Tag()
            if (
                not k.GetFileInformationByHandleEx(
                    handle, 9, C.byref(tag), C.sizeof(tag)
                )
                or tag.attributes & 0x400
            ):
                raise ValueError(
                    f"trust component has reparse/unknown attributes: {component}"
                )
            if bool(tag.attributes & 0x10) == final:
                raise ValueError("trust anchor is not a regular file/directory chain")
            owner, dacl, sd = C.c_void_p(), C.c_void_p(), C.c_void_p()
            if (
                a.GetSecurityInfo(
                    handle, 1, 5, C.byref(owner), None, C.byref(dacl), None, C.byref(sd)
                )
                != 0
            ):
                raise ValueError("cannot inspect owner/DACL of trust path")
            try:
                entries = None
                if dacl:
                    header = C.cast(dacl, C.POINTER(ACL)).contents
                    entries = []
                    for n in range(header.count):
                        ptr = C.c_void_p()
                        if not a.GetAce(dacl, n, C.byref(ptr)):
                            raise ValueError("cannot read trust path ACE")
                        item = C.cast(ptr, C.POINTER(ACE)).contents
                        if item.type not in (0, 1) or item.size < 12:
                            raise ValueError("unsupported/malformed trust path ACE")
                        entries.append(
                            {
                                "type": item.type,
                                "flags": item.flags,
                                "mask": item.mask,
                                "sid": sid_string(ptr.value + 8),
                            }
                        )
                check_acl(sid_string(owner), entries, ancestor=not final)
            finally:
                if sd:
                    k.LocalFree(sd)
        buffer, count = C.create_string_buffer(65537), W.DWORD()
        if (
            not k.ReadFile(handles[-1], buffer, len(buffer), C.byref(count), None)
            or count.value > 65536
        ):
            raise ValueError("trust anchor cannot be read within 64 KiB bound")
        return buffer.raw[: count.value]
    finally:
        for handle in reversed(handles):
            k.CloseHandle(handle)


def posix_check(path: Path) -> None:
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor /= part
        metadata = cursor.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or metadata.st_uid != 0
            or stat.S_IMODE(metadata.st_mode) & 0o022
        ):
            raise ValueError(
                f"system trust path must be root-owned, non-symlink and write-protected: {cursor}"
            )


def read_root(expected: str) -> tuple[dict, Path]:
    path = system_directory() / "trust-root.json"
    if sys.platform == "win32":
        windows_standard_token()
        raw = windows_read_protected(path)
    else:
        posix_check(path)
        raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(
            "UIOS attestation trust root does not match the active fidelity contract pin"
        )
    value = json.loads(raw)
    validate_root(value)
    return value, path


def validate_root(value: dict) -> None:
    if (
        set(value)
        != {"schema_version", "key_id", "algorithm", "modulus_hex", "exponent"}
        or value["schema_version"] != "uios.trust-root/v0.5"
        or value["algorithm"] != "rsa-pkcs1v15-sha256"
    ):
        raise ValueError("public root schema is invalid; never import private material")
    modulus = value["modulus_hex"]
    if (
        not isinstance(modulus, str)
        or any(c not in "0123456789abcdef" for c in modulus)
        or not 512 <= len(modulus) <= 2048
        or int(modulus, 16).bit_length() < 2048
        or type(value["exponent"]) is not int
        or value["exponent"] != 65537
    ):
        raise ValueError(
            "public root requires a 2048-8192 bit RSA key and exponent 65537"
        )
    if (
        not isinstance(value["key_id"], str)
        or not value["key_id"]
        or len(value["key_id"]) > 128
    ):
        raise ValueError("public root key id is invalid")
