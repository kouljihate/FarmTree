"""Two-way sync between the on-device database and the MongoDB Atlas cluster.

The connection string carries a password, so it never lives in the repository:

* ``FARMTREE_MONGO_URI`` (environment) wins, useful for desktop runs;
* otherwise ``data/mongo_uri.txt``, written with mode 0600 and gitignored —
  that is also where the app asks for it on Android, since a phone has no env.

``data/`` is excluded from the APK build, so neither file ships inside an install.
Nothing in this module logs, prints or returns the raw URI; ``target()`` yields
only ``host/database``.

The merge is last-write-wins per record on ``updated_at``. Records are matched by
their ``uid`` (not the TinyDB doc_id, which is per-device), and deletions travel as
tombstones (``deleted: True``) so a tree deleted on the phone disappears elsewhere
instead of being pulled back down.

Two properties keep the sync cheap and honest:

* only the metadata (``_id`` + ``updated_at``) is downloaded up front, so a sync
  no longer loads every photo of every tree just to compare two timestamps;
* uploads go out as one ``bulk_write`` and fall back to per-record writes, so a
  single oversized document costs that record instead of the whole sync.
"""

import json
import logging
import os
import tempfile
import threading
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

from app import database as db

logger = logging.getLogger("farmtree")

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
URI_PATH = os.path.join(DATA_DIR, "mongo_uri.txt")
STATE_PATH = os.path.join(DATA_DIR, "sync_state.json")

DEFAULT_DB_NAME = "farmtree"
COLLECTION = "trees"
SERVER_TIMEOUT_MS = 8000
# How many uids go into one ``$in`` fetch, small enough for a phone connection.
FETCH_CHUNK = 200
# Records written per bulk request: a batch, not one call per tree.
PUSH_BATCH = 50

# The project list lives in the shared FIS database, collection ``project``.
PROJECT_DB = "FIS"
PROJECT_COLLECTION = "project"
# Which project this device copies its trees into. Device-only, like the URI.
PROJECT_PATH = os.path.join(DATA_DIR, "project.json")

_lock = threading.Lock()
_syncing = False

# The URI is read from disk on every status() call otherwise, and status() runs on
# every Settings rebuild and every Logs refresh. Invalidated by set_uri/clear_uri.
_uri_cache: str | None = None
_uri_loaded = False

# Status codes the UI maps to translated labels.
NOT_CONFIGURED = "not_configured"
DRIVER_MISSING = "driver_missing"
READY = "ready"
OK = "ok"
ERROR = "error"


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #

def _driver_available() -> bool:
    try:
        import pymongo  # noqa: F401
        return True
    except Exception:
        return False


def _normalize(uri: str) -> str:
    """Percent-encode a password that was pasted with reserved characters.

    ``user:p@ssw0rd@host`` is the shape Atlas shows in some places, but an
    unescaped ``@`` (or ``:``, ``/``) in the password breaks URI parsing, so the
    credential part is re-quoted before use.
    """
    uri = (uri or "").strip()
    if not uri.startswith(("mongodb://", "mongodb+srv://")):
        return ""
    if "@" not in uri:
        return uri
    scheme, rest = uri.split("://", 1)
    creds, host = rest.rsplit("@", 1)
    if ":" not in creds:
        return uri
    user, password = creds.split(":", 1)
    # Unquote first: the stored form is already encoded, and encoding it again on
    # every read would turn %40 into %2540.
    quoted = quote(unquote(password), safe="")
    if quoted == password:
        return uri
    return f"{scheme}://{user}:{quoted}@{host}"


def _reset_uri_cache() -> None:
    global _uri_cache, _uri_loaded
    _uri_cache = None
    _uri_loaded = False


def _read_uri() -> str | None:
    """The connection string from the environment or the device-only file."""
    env = os.environ.get("FARMTREE_MONGO_URI", "").strip()
    if env:
        return _normalize(env) or None
    try:
        with open(URI_PATH, "r", encoding="utf-8") as f:
            stored = f.read().strip()
    except FileNotFoundError:
        return None
    except Exception as ex:
        logger.warning("Could not read the stored connection string: %s", ex)
        return None
    return _normalize(stored) or None


def get_uri() -> str | None:
    """The resolved connection string, cached until it is changed."""
    global _uri_cache, _uri_loaded
    if _uri_loaded:
        return _uri_cache
    _uri_cache = _read_uri()
    _uri_loaded = True
    return _uri_cache


def is_configured() -> bool:
    return get_uri() is not None


def set_uri(uri: str) -> bool:
    """Store the connection string on this device only, readable by the owner."""
    normalized = _normalize(uri)
    if not normalized:
        return False
    previous = target()
    tmp_path = None
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, prefix=".mongo_uri_", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(normalized)
        os.replace(tmp_path, URI_PATH)
        try:
            os.chmod(URI_PATH, 0o600)
        except OSError:
            pass
        _reset_uri_cache()
        if target() != previous:
            # A different server: the stored "last sync" belongs to the old one.
            _remove_state()
        logger.info("Saved a new cloud connection string for %s", target())
        return True
    except Exception as ex:
        logger.warning("Could not save the cloud connection string: %s", ex)
        try:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False


def clear_uri() -> bool:
    try:
        os.remove(URI_PATH)
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not remove the connection string: %s", ex)
        return False
    _reset_uri_cache()
    # The last-sync time described a server this device no longer knows.
    _remove_state()
    return True


def target() -> str:
    """``host/database`` for display — never the user or the password."""
    uri = get_uri()
    if not uri:
        return ""
    try:
        parts = urlsplit(uri)
        host = parts.hostname or ""
        name = (parts.path or "").lstrip("/").split("?")[0] or DEFAULT_DB_NAME
    except Exception:
        return ""
    return f"{host}/{name}" if host else ""


def _database_name(uri: str) -> str:
    try:
        name = (urlsplit(uri).path or "").lstrip("/").split("?")[0]
    except Exception:
        return DEFAULT_DB_NAME
    return name or DEFAULT_DB_NAME


# --------------------------------------------------------------------------- #
# Project (the cloud target of the local trees)
# --------------------------------------------------------------------------- #

def load_project() -> str:
    """The project this device syncs with, or an empty string."""
    try:
        with open(PROJECT_PATH, "r", encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            return str(stored.get("name") or "").strip()
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not read the selected project: %s", ex)
    return ""


def set_project(name: str) -> bool:
    """Remember which cloud project the local trees are copied into."""
    name = (name or "").strip()
    if not name:
        return False
    previous = load_project()
    tmp_path = None
    try:
        # Same folder as the target: os.replace cannot cross drives on Windows.
        folder = os.path.dirname(PROJECT_PATH) or DATA_DIR
        os.makedirs(folder, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=folder, prefix=".project_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"name": name}, f, indent=4, ensure_ascii=False)
        os.replace(tmp_path, PROJECT_PATH)
    except Exception as ex:
        logger.warning("Could not save the selected project: %s", ex)
        try:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False
    if previous and previous != name:
        # The stored counts and last-sync stamp described another project.
        _remove_state()
    logger.info("Cloud project set to %s", name)
    return True


def collection_name(project_name: str | None = None) -> str:
    """Mongo collection name for a project name, with safe characters only."""
    raw = (project_name if project_name is not None else load_project()).strip()
    if not raw:
        return COLLECTION
    # Dots become underscores too, so a name can never start with ``system.``.
    safe = "".join(ch if (ch.isalnum() or ch in "_-") else "_" for ch in raw).strip("_")
    return safe or COLLECTION


def list_projects() -> list[str]:
    """Project names from the cloud ``FIS.project`` collection.

    Blocking: callers run it in a worker thread. Raises ``RuntimeError`` with a
    status code (``not_configured`` / ``driver_missing``) or the driver's error
    message when the list cannot be read; the message never has credentials.
    """
    uri = get_uri()
    if not uri:
        raise RuntimeError(NOT_CONFIGURED)
    if not _driver_available():
        raise RuntimeError(DRIVER_MISSING)
    from pymongo import MongoClient

    client = MongoClient(
        uri,
        serverSelectionTimeoutMS=SERVER_TIMEOUT_MS,
        connectTimeoutMS=SERVER_TIMEOUT_MS,
        appname="FarmTree",
    )
    try:
        client.admin.command("ping")
        names: list[str] = []
        for doc in client[PROJECT_DB][PROJECT_COLLECTION].find({}):
            name = ""
            for key in ("name", "project", "project_name", "title", "label"):
                value = doc.get(key)
                if isinstance(value, str) and value.strip():
                    name = value.strip()
                    break
            if not name and doc.get("_id") is not None:
                name = str(doc["_id"]).strip()
            if name and name not in names:
                names.append(name)
    finally:
        client.close()
    names.sort(key=str.lower)
    return names


# --------------------------------------------------------------------------- #
# Sync state (shown in Settings)
# --------------------------------------------------------------------------- #

def load_state() -> dict:
    state = {
        "last_sync": None,
        "last_ok": None,
        "pushed": 0,
        "pulled": 0,
        "failed": 0,
        "batches": 0,
        "visits": 0,
        "project": "",
        "error": None,
    }
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            state.update({k: stored.get(k, v) for k, v in state.items()})
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not read the sync state: %s", ex)
    return state


def _save_state(state: dict) -> None:
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, prefix=".sync_state_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=4)
        os.replace(tmp_path, STATE_PATH)
    except Exception as ex:
        logger.warning("Could not save the sync state: %s", ex)


def _remove_state() -> None:
    try:
        os.remove(STATE_PATH)
    except FileNotFoundError:
        pass
    except Exception as ex:
        logger.warning("Could not remove the sync state: %s", ex)


def status() -> dict:
    """Everything Settings needs, without touching the network."""
    state = load_state()
    configured = is_configured()
    driver = _driver_available()
    if not configured:
        code = NOT_CONFIGURED
    elif not driver:
        code = DRIVER_MISSING
    elif state.get("last_ok") is True:
        code = OK
    elif state.get("last_ok") is False:
        code = ERROR
    else:
        code = READY
    return {
        "code": code,
        "configured": configured,
        "driver": driver,
        "target": target(),
        "project": state.get("project") or load_project(),
        "collection": collection_name(),
        "last_sync": state.get("last_sync"),
        "pushed": state.get("pushed", 0),
        "pulled": state.get("pulled", 0),
        "failed": state.get("failed", 0),
        "error": state.get("error"),
        "syncing": _syncing,
    }


# --------------------------------------------------------------------------- #
# Merge
# --------------------------------------------------------------------------- #

def _stamp(record: dict) -> float:
    """Epoch seconds for ``updated_at``; unknown or malformed counts as oldest."""
    raw = record.get("updated_at")
    if not raw:
        return 0.0
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _clean(record: dict) -> dict:
    """A record as it is stored in Mongo: no TinyDB id, ``_id`` added by the caller."""
    return {k: v for k, v in record.items() if k not in ("_id", "id")}


def _payload(record: dict) -> str:
    """Canonical record text, used only to break an exact timestamp tie."""
    return json.dumps(_clean(record), sort_keys=True, default=str)


def decide(mine: dict, theirs: dict) -> str:
    """Compare timestamps only: ``"push"``, ``"pull"`` or ``"tie"``.

    ``theirs`` may be a metadata-only document (``_id`` + ``updated_at``), which
    is what lets a sync compare the whole collection without downloading it.
    """
    mine_at, theirs_at = _stamp(mine), _stamp(theirs)
    if theirs_at > mine_at:
        return "pull"
    if mine_at > theirs_at:
        return "push"
    return "tie"


def merge(local: list[dict], remote: list[dict]) -> tuple[list[dict], list[dict], int]:
    """Decide which side wins for every uid.

    Returns ``(to_push, to_apply_locally, conflicts)``. Records missing a uid are
    ignored: ``database.sync_snapshot()`` stamps them first.

    Equal timestamps (legacy second-resolution stamps, or two writes inside the
    same second) are broken by the record text, so both devices pick the same
    winner instead of each keeping its own copy forever.
    """
    local_by_uid = {r["uid"]: r for r in local if r.get("uid")}
    remote_by_uid = {r["uid"]: r for r in remote if r.get("uid")}
    to_push: list[dict] = []
    to_pull: list[dict] = []
    conflicts = 0
    for uid in set(local_by_uid) | set(remote_by_uid):
        mine = local_by_uid.get(uid)
        theirs = remote_by_uid.get(uid)
        if mine and theirs:
            verdict = decide(mine, theirs)
            if verdict == "tie":
                mine_text, theirs_text = _payload(mine), _payload(theirs)
                if mine_text == theirs_text:
                    continue
                verdict = "push" if mine_text > theirs_text else "pull"
            conflicts += 1
            if verdict == "push":
                to_push.append(_clean(mine))
            else:
                to_pull.append(_clean(theirs))
        elif mine:
            to_push.append(_clean(mine))
        else:
            to_pull.append(_clean(theirs))
    return to_push, to_pull, conflicts


# --------------------------------------------------------------------------- #
# Mongo helpers
# --------------------------------------------------------------------------- #

def _fetch_full(collection, uids: list[str]) -> list[dict]:
    """Whole documents for the uids that actually need pulling, in chunks."""
    docs: list[dict] = []
    for start in range(0, len(uids), FETCH_CHUNK):
        chunk = uids[start:start + FETCH_CHUNK]
        docs.extend(collection.find({"_id": {"$in": chunk}}))
    return docs


def _visit_count(records: list[dict]) -> int:
    """Visits carried by these records; each tree document holds all its visits."""
    return sum(len(r.get("visits") or []) for r in records)


def _push_records(collection, records: list[dict], replace_one_cls, bulk_error_cls) -> tuple[int, int, int, int]:
    """Upload in batches of ``PUSH_BATCH``, then retry failures one by one.

    A whole batch of trees (with every visit they carry) goes up in one
    ``bulk_write``. A single document over Mongo's 16 MB limit (a tree with many
    base64 photos) used to abort the whole sync; now it only costs that record.

    Returns ``(pushed, failed, batches, visits)``.
    """
    if not records:
        return 0, 0, 0, 0
    pushed = 0
    failed = 0
    batches = 0
    visits = 0
    for start in range(0, len(records), PUSH_BATCH):
        chunk = records[start:start + PUSH_BATCH]
        batches += 1
        operations = [
            replace_one_cls({"_id": r["uid"]}, {**r, "_id": r["uid"]}, upsert=True)
            for r in chunk
        ]
        try:
            collection.bulk_write(operations, ordered=False)
            pushed += len(chunk)
            visits += _visit_count(chunk)
            continue
        except bulk_error_cls as ex:
            logger.warning("Batch upload failed, retrying record by record: %s", ex)

        for record in chunk:
            uid = record["uid"]
            try:
                collection.replace_one({"_id": uid}, {**record, "_id": uid}, upsert=True)
                pushed += 1
                visits += _visit_count([record])
            except Exception as ex:
                failed += 1
                logger.warning("Could not upload record %s: %s", uid, type(ex).__name__)
    return pushed, failed, batches, visits


def sync_now() -> dict:
    """Push local changes and pull remote ones. Safe to call from a worker thread."""
    global _syncing
    if not _lock.acquire(blocking=False):
        return {"ok": False, "error": "busy", "pushed": 0, "pulled": 0, "failed": 0}
    _syncing = True
    result = {
        "ok": False, "error": None, "pushed": 0, "pulled": 0, "failed": 0,
        "batches": 0, "visits": 0, "project": load_project(), "at": None,
    }
    try:
        uri = get_uri()
        if not uri:
            result["error"] = NOT_CONFIGURED
            return result
        try:
            from pymongo import MongoClient, ReplaceOne
            from pymongo.errors import BulkWriteError
        except ImportError:
            result["error"] = DRIVER_MISSING
            return result

        db.ensure_sync_fields()
        local = {r["uid"]: r for r in db.sync_snapshot() if r.get("uid")}
        client = MongoClient(
            uri,
            serverSelectionTimeoutMS=SERVER_TIMEOUT_MS,
            connectTimeoutMS=SERVER_TIMEOUT_MS,
            appname="FarmTree",
            tz_aware=False,
        )
        try:
            client.admin.command("ping")
            project = load_project()
            if project:
                # The selected project names its own collection in the FIS database.
                collection = client[PROJECT_DB][collection_name(project)]
            else:
                collection = client[_database_name(uri)][COLLECTION]

            # Compare on metadata: downloading every record just to read two
            # timestamps is what made a sync cost as much as the whole database.
            remote_meta = {
                doc["_id"]: {"uid": doc["_id"], "updated_at": doc.get("updated_at")}
                for doc in collection.find({}, {"updated_at": 1})
                if doc.get("_id")
            }

            push_uids: list[str] = []
            pull_uids: list[str] = []
            ties: list[str] = []
            conflicts = 0
            for uid in set(local) | set(remote_meta):
                mine = local.get(uid)
                theirs = remote_meta.get(uid)
                if mine is not None and theirs is not None:
                    conflicts += 1
                    verdict = decide(mine, theirs)
                    if verdict == "push":
                        push_uids.append(uid)
                    elif verdict == "pull":
                        pull_uids.append(uid)
                    else:
                        ties.append(uid)
                elif mine is not None:
                    push_uids.append(uid)
                else:
                    pull_uids.append(uid)

            # Equal stamps need the record text to pick the same winner on every
            # device, so fetch only those documents.
            for doc in _fetch_full(collection, ties):
                uid = doc.get("_id")
                mine = local.get(uid)
                if mine is None:
                    continue
                mine_text, theirs_text = _payload(mine), _payload(doc)
                if mine_text > theirs_text:
                    push_uids.append(uid)
                elif mine_text < theirs_text:
                    pull_uids.append(uid)

            pushed, failed, batches, visits = _push_records(
                collection, [local[uid] for uid in push_uids], ReplaceOne, BulkWriteError
            )
            pulled = 0
            remote_docs = _fetch_full(collection, pull_uids)
            visits += _visit_count(remote_docs)
            if remote_docs:
                try:
                    pulled = db.apply_sync_records(remote_docs)
                except Exception as ex:
                    failed += len(remote_docs)
                    logger.warning(
                        "Could not apply %s pulled records: %s", len(remote_docs), ex
                    )

            result["pushed"] = pushed
            result["pulled"] = pulled
            result["failed"] = failed
            result["batches"] = batches
            result["visits"] = visits
            result["project"] = project
            result["ok"] = True
            if failed:
                result["error"] = "partial"
            logger.info(
                "Cloud sync with %s: %s pushed, %s pulled, %s failed, %s conflicts",
                target(), pushed, pulled, failed, conflicts,
            )
        finally:
            client.close()

        result["at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        _save_state({
            "last_sync": result["at"],
            "last_ok": result["ok"],
            "pushed": result["pushed"],
            "pulled": result["pulled"],
            "failed": result["failed"],
            "batches": result.get("batches", 0),
            "visits": result.get("visits", 0),
            "project": result.get("project") or load_project(),
            "error": result["error"],
        })
        return result
    except Exception as ex:
        # Only the error type and message: the message never includes credentials,
        # but the URI itself is never formatted into a log line.
        message = f"{type(ex).__name__}: {ex}"
        logger.warning("Cloud sync failed: %s", message)
        result["error"] = message
        result["ok"] = False
        previous = load_state()
        _save_state({
            "last_sync": previous.get("last_sync"),
            "last_ok": False,
            "pushed": 0,
            "pulled": 0,
            "failed": result["failed"],
            "batches": 0,
            "visits": 0,
            "project": previous.get("project") or load_project(),
            "error": message,
        })
        return result
    finally:
        _syncing = False
        _lock.release()
