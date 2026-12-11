"""Local authentication for FarmTree.

Everything stays on the device: users are stored in ``data/users.json`` with
salted SHA-256 password hashes, and the active session is persisted in
``data/session.json`` so a worker can log in while offline. No credentials are
ever shipped inside the APK (``data/`` is excluded from the build).
"""

import hashlib
import json
import logging
import os
import secrets
import tempfile

logger = logging.getLogger("farmtree")

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
USERS_PATH = os.path.join(DATA_DIR, "users.json")
SESSION_PATH = os.path.join(DATA_DIR, "session.json")


def _ensure_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def _hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return salt, digest


def _load_users() -> dict:
    try:
        with open(USERS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not read users file: %s", ex)
    return {}


def _save_users(users: dict) -> bool:
    _ensure_dir()
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".users_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(users, f, indent=4, ensure_ascii=False)
        os.replace(tmp, USERS_PATH)
        try:
            os.chmod(USERS_PATH, 0o600)
        except OSError:
            pass
        return True
    except Exception as ex:
        logger.warning("Could not save users file: %s", ex)
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False


def list_users() -> list[dict]:
    return list(_load_users().values())


def get_user(username: str) -> dict | None:
    users = _load_users()
    user = users.get(username)
    if user is None:
        return None
    # Never expose the hash to callers.
    return {k: v for k, v in user.items() if k not in ("salt", "password_hash")}


def create_user(username: str, password: str, lands: list[str] | None = None,
                role: str = "worker") -> bool:
    username = (username or "").strip()
    if not username or not password:
        return False
    users = _load_users()
    if username in users:
        return False
    salt, digest = _hash_password(password)
    users[username] = {
        "username": username,
        "salt": salt,
        "password_hash": digest,
        "role": role,
        "lands": lands if lands is not None else ["*"],
    }
    return _save_users(users)


def authenticate(username: str, password: str) -> dict | None:
    users = _load_users()
    user = users.get((username or "").strip())
    if not user:
        return None
    salt = user.get("salt", "")
    expected = user.get("password_hash", "")
    _, digest = _hash_password(password, salt)
    if not secrets.compare_digest(digest, expected):
        return None
    return {k: v for k, v in user.items() if k not in ("salt", "password_hash")}


def update_user(username: str, **fields) -> bool:
    users = _load_users()
    if username not in users:
        return False
    for key in ("lands", "role", "password"):
        if key in fields:
            if key == "password":
                salt, digest = _hash_password(fields[key])
                users[username]["salt"] = salt
                users[username]["password_hash"] = digest
            else:
                users[username][key] = fields[key]
    return _save_users(users)


def delete_user(username: str) -> bool:
    users = _load_users()
    if username not in users:
        return False
    del users[username]
    return _save_users(users)


def save_session(username: str) -> bool:
    _ensure_dir()
    try:
        fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".session_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"username": username}, f)
        os.replace(tmp, SESSION_PATH)
        return True
    except Exception as ex:
        logger.warning("Could not save session: %s", ex)
        return False


def load_session() -> str | None:
    try:
        with open(SESSION_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data.get("username")
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not read session: %s", ex)
    return None


def clear_session() -> None:
    try:
        os.remove(SESSION_PATH)
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not clear session: %s", ex)


def ensure_default_users() -> None:
    """Create a first-run admin account if no users exist yet."""
    if _load_users():
        return
    create_user("admin", "admin123", lands=["*"], role="admin")
    create_user("worker", "worker123", lands=["Land 1"], role="worker")
    logger.info("Created default accounts (admin/worker) on first run")


def user_lands(user: dict | None) -> list[str]:
    if not user:
        return ["*"]
    lands = user.get("lands") or ["*"]
    if "*" in lands:
        return ["*"]
    return lands


def can_access_land(user: dict | None, land: str) -> bool:
    lands = user_lands(user)
    if "*" in lands:
        return True
    return (land or "") in lands
