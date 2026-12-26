"""Private POSIX workspace. Never store bearer tokens or project configuration."""
import hmac
import os
import secrets
import stat
from pathlib import Path

ROOT = Path(".failforge")


def private_file(name):
    ROOT.mkdir(mode=0o700, exist_ok=True)
    info = ROOT.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Expected an owner-only .failforge directory")
    path = ROOT / name
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or info.st_mode & 0o077):
        raise PermissionError("Unsafe local storage")
    return path


def key(name):
    path = private_file(name)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            value = f.read(33)
        if len(value) != 32:
            raise ValueError("Invalid local key")
        return value
    value = secrets.token_bytes(32)
    with os.fdopen(fd, "wb") as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    return value


def signing_key(salt):
    return hmac.digest(key("dashboard.key"), b"FAILFORGE/pair/v1:" + salt, "sha256")
