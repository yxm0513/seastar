"""Password hashing compatible with legacy Werkzeug hash formats.

Uses only the Python standard library; existing databases storing
``scrypt:<n>:<r>:<p>$<salt>$<hex>`` or ``pbkdf2:<hash>:<iter>$<salt>$<hex>``
continue to work without resetting user passwords.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

_SALT_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _gen_salt(length: int = 16) -> str:
    return "".join(secrets.choice(_SALT_ALPHABET) for _ in range(length))


def generate_password_hash(password: str, method: str = "scrypt", salt_length: int = 16) -> str:
    salt = _gen_salt(salt_length)
    parts = method.split(":")
    name = parts[0]
    args = parts[1:]
    pb = password.encode("utf-8")
    sb = salt.encode("utf-8")
    if name == "scrypt":
        n, r, p = (int(x) for x in args) if args else (2 ** 15, 8, 1)
        digest = hashlib.scrypt(pb, salt=sb, n=n, r=r, p=p, maxmem=132 * n * r * p).hex()
        return f"scrypt:{n}:{r}:{p}${salt}${digest}"
    if name == "pbkdf2":
        hash_name = args[0] if args else "sha256"
        iterations = int(args[1]) if len(args) > 1 else 600000
        digest = hashlib.pbkdf2_hmac(hash_name, pb, sb, iterations).hex()
        return f"pbkdf2:{hash_name}:{iterations}${salt}${digest}"
    raise ValueError(f"unsupported password hash method: {name}")


def check_password_hash(stored: str, password: str) -> bool:
    if not isinstance(stored, str) or not isinstance(password, str):
        return False
    try:
        method, salt, expected = stored.split("$", 2)
        parts = method.split(":")
        name = parts[0]
        args = parts[1:]
        pb = password.encode("utf-8")
        sb = salt.encode("utf-8")
        if name == "scrypt":
            n, r, p = (int(x) for x in args) if args else (2 ** 15, 8, 1)
            digest = hashlib.scrypt(pb, salt=sb, n=n, r=r, p=p, maxmem=132 * n * r * p).hex()
        elif name == "pbkdf2":
            hash_name = args[0] if args else "sha256"
            iterations = int(args[1]) if len(args) > 1 else 600000
            digest = hashlib.pbkdf2_hmac(hash_name, pb, sb, iterations).hex()
        elif name in ("sha1", "md5"):
            digest = hashlib.new(name, sb + pb).hexdigest()
        else:
            return False
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError, OverflowError):
        return False
