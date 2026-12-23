"""Explicit deployment scope, private per-guild state and local credential storage.

Importing this module never reads a vault. Call configure() before starting clients.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

ASSETS = Path(__file__).resolve().parents[1] / "assets"
_DEFAULT = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
BASE = Path(os.environ.get("BUDDIES_HOME") or _DEFAULT / "DiscordAIBuddies").expanduser().resolve()
VAULT = BASE / "config.secret"
HOME = BASE / "unconfigured"
NAMES = ("DEEPSEEK_API_KEY", "KOKO_TOKEN", "RIKA_TOKEN", "MIMI_TOKEN",
         "ZENO_TOKEN", "NIKO_TOKEN", "YUKI_TOKEN")
IDS = ("GUILD_ID", "GENERAL_CHANNEL_ID", "ROLES_CHANNEL_ID", "TEST_CHANNEL_ID")
FIELDS = IDS + NAMES
GUILD_ID = GENERAL_CHANNEL_ID = ROLES_CHANNEL_ID = TEST_CHANNEL_ID = 0
UNBOUND = tuple(range(-1, -7, -1))
APP_IDS = UNBOUND
MACHINE = False  # Only hosted.py turns this on. Its folder is closed to ordinary accounts and the owner can move the data on.


class ConfigError(ValueError):
    """A message safe to show in a terminal. Never include the offending value."""


def private_dir(directory):
    if directory.resolve().is_relative_to(ASSETS.parent):
        raise ConfigError("Choose a private BUDDIES_HOME folder outside this repository.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix" and (directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077):
        raise ConfigError("Use an owner-only BUDDIES_HOME directory (mode 0700).")


def replace(path, data):
    """Write the whole new file to disk before it takes the old one's place, so a power cut can't leave half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        for wait in (0.02, 0.05, 0.1, 0.2, None):
            try:
                os.replace(temp, path)
                break
            except PermissionError:  # Someone is reading the old file right now, often a virus scanner.
                if wait is None:
                    raise
                time.sleep(wait)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def atomic_write(path, data):
    private_dir(path.parent)
    replace(path, data)


def _portable_protect(data, decrypt):
    from cryptography.fernet import Fernet, InvalidToken
    private_dir(BASE)
    key = BASE / "storage.key"
    if not key.exists() and not decrypt:
        try:
            with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(Fernet.generate_key())
        except FileExistsError:
            pass
    if key.is_symlink() or key.stat().st_uid != os.getuid() or key.stat().st_mode & 0o077:
        raise ConfigError("Use an owner-only local storage key (mode 0600).")
    try:
        cipher = Fernet(key.read_bytes())
        return cipher.decrypt(data) if decrypt else cipher.encrypt(data)
    except (InvalidToken, ValueError):
        raise ConfigError("Cannot unlock the data with this local storage key.") from None


def protect(data, decrypt=False):
    if sys.platform != "win32":
        return _portable_protect(data, decrypt)
    import ctypes as ct
    from ctypes import wintypes as wt

    class Blob(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("data", ct.POINTER(ct.c_ubyte))]

    buf = (ct.c_ubyte * len(data)).from_buffer_copy(data)
    inp, out = Blob(len(data), buf), Blob()
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    flags = 1 if decrypt or not MACHINE else 5  # Never ask the user anything. 4 is CRYPTPROTECT_LOCAL_MACHINE.
    if not fn(ct.byref(inp), None, None, None, None, flags, ct.byref(out)):
        raise ConfigError("Windows cannot unlock or save data under this account.")
    try:
        return ct.string_at(out.data, out.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.cast(out.data, ct.c_void_p))


def saved():
    if not VAULT.exists():
        return {}
    try:
        data = json.loads(protect(VAULT.read_bytes(), True))
        if not isinstance(data, dict) or any(k not in FIELDS or not isinstance(v, str)
                                             for k, v in data.items()):
            raise ValueError
        return data
    except (ValueError, OSError):
        raise ConfigError("Local configuration could not be read. Check the account and BUDDIES_HOME.") from None


def read():
    """A variable set to an empty string explicitly clears a stored field for this run."""
    data = saved()
    return {k: os.getenv("BUDDIES_" + k, data.get(k, "")).strip() for k in FIELDS}


def load():
    data = read()
    return tuple(data[k] for k in NAMES)


def validate(data):
    for key in IDS:
        value = data.get(key, "")
        if not value and key != "GUILD_ID":
            continue
        if not re.fullmatch(r"[1-9][0-9]{14,19}", value) or int(value) >= 2**64:
            raise ConfigError(f"Enter a numeric Discord {key} copied with Developer Mode.")
    for key in NAMES:
        value = data.get(key, "")
        if not value and key != NAMES[0]:
            continue
        if (not 15 <= len(value) <= 512 or not value.isascii()
                or not value.isprintable() or " " in value
                or value.startswith("sk-") != (key == NAMES[0])):
            raise ConfigError(f"Check {key}. Use the complete key or bot token, without a prefix or spaces.")
    tokens = [data[k] for k in NAMES[1:] if data.get(k)]
    if not tokens:
        raise ConfigError("Add a Discord bot token for at least one character.")
    if len(set(tokens)) != len(tokens):
        raise ConfigError("Each character needs a different Discord bot token.")
    roles = data.get("ROLES_CHANNEL_ID")
    if (roles or data.get("GENERAL_CHANNEL_ID")) and not data.get("KOKO_TOKEN"):
        raise ConfigError("Join greetings and badge setup need Koko's token.")
    if roles and roles in {data.get("GENERAL_CHANNEL_ID"), data.get("TEST_CHANNEL_ID")}:
        raise ConfigError("Use a separate channel for the role picker.")


def save_config(data):
    """Save only fields entered locally. Never copy environment secrets into the vault."""
    local = {k: data[k].strip() for k in FIELDS if data.get(k)}
    effective = {k: os.environ.get("BUDDIES_" + k, local.get(k, "")).strip() for k in FIELDS}
    validate(effective)
    atomic_write(VAULT, protect(json.dumps(local).encode("utf-8")))


def save(*values):
    """The desktop editor may update credentials for its existing server only."""
    data = saved()
    for key, value in zip(NAMES, values, strict=True):
        if "BUDDIES_" + key not in os.environ:
            data[key] = value
    save_config(data)


def configure(data):
    global GUILD_ID, GENERAL_CHANNEL_ID, ROLES_CHANNEL_ID, TEST_CHANNEL_ID, HOME, APP_IDS
    validate(data)
    private_dir(BASE)
    GUILD_ID, GENERAL_CHANNEL_ID, ROLES_CHANNEL_ID, TEST_CHANNEL_ID = (
        int(data.get(k) or 0) for k in IDS
    )
    HOME = BASE / str(GUILD_ID)
    private_dir(HOME)
    APP_IDS = UNBOUND
    return tuple(data.get(k, "") for k in NAMES)


def bind(index, user_id):
    """Use only the authenticated Discord account. Never infer IDs from token text."""
    global APP_IDS
    if type(user_id) is not int or user_id <= 0 or not 0 <= index < len(APP_IDS):
        return False
    if APP_IDS[index] == user_id:
        return True
    if APP_IDS[index] != UNBOUND[index] or user_id in APP_IDS:
        return False
    APP_IDS = APP_IDS[:index] + (user_id,) + APP_IDS[index + 1:]
    return True
