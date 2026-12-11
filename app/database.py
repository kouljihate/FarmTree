import os
import json
import uuid
import base64
import shutil
import logging
import tempfile
import threading
from datetime import datetime, timezone
from tinydb import TinyDB
from tinydb.storages import JSONStorage
from tinydb.middlewares import CachingMiddleware

from app.config import LOCAL_ONLY

logger = logging.getLogger("farmtree")

if LOCAL_ONLY:
    # Do not even load the cloud module while the app is local-only.
    fs_available = lambda: False
    fs_health_check = lambda: False
else:
    try:
        from app.firestore_db import (
            is_available as fs_available,
            health_check as fs_health_check,
            insert_tree_firestore,
            get_tree_firestore,
            get_all_trees_firestore,
            update_tree_firestore,
            add_visit_firestore,
            update_tree_status_firestore,
            delete_tree_firestore,
            search_trees_firestore,
        )
    except ImportError:
        fs_available = lambda: False
        fs_health_check = lambda: False

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "trees.json")
PHOTOS_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "photos")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "backups")

_db: TinyDB | None = None
_trees_cache: list[dict] | None = None
_storage_mode: str = "local"
# Land/project filter for the logged-in worker. None or ["*"] means "see all".
_allowed_lands: list[str] | None = None

# Every mutating path takes this lock. The cloud sync writes from a worker thread
# (`asyncio.to_thread`) while the UI keeps writing on the event-loop thread, and
# TinyDB with CachingMiddleware holds the whole file in memory and flushes it —
# so two writers can silently overwrite each other. One process-wide writer lock
# makes them serialise instead. It is reentrant because insert/update check the
# tree-code uniqueness first, which also runs under the lock.
_write_lock = threading.RLock()


def _now_iso() -> str:
    """UTC timestamp used to order local and remote copies during a sync.

    Microseconds, not seconds: two devices writing within the same second used
    to produce identical stamps, which the merge could not order, leaving both
    copies divergent.
    """
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _new_uid() -> str:
    return uuid.uuid4().hex


def _stamp_of(record: dict) -> float:
    """Epoch seconds for ``updated_at``; missing or malformed counts as oldest."""
    raw = record.get("updated_at") if isinstance(record, dict) else None
    if not raw:
        return 0.0
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def ensure_sync_fields() -> int:
    """Give every stored tree a stable uid and an updated_at stamp.

    Records written before cloud sync existed have neither, so a sync could not
    tell which copy is newer or match the same tree across devices. Returns how
    many records were touched.
    """
    if _use_firestore():
        return 0
    with _write_lock:
        table = get_db().table("trees")
        touched = 0
        for doc in table.all():
            updates = {}
            if not doc.get("uid"):
                updates["uid"] = _new_uid()
            if not doc.get("updated_at"):
                updates["updated_at"] = _now_iso()
            if updates:
                table.update(updates, doc_ids=[doc.doc_id])
                touched += 1
        if touched:
            _flush_db()
            invalidate_cache()
    return touched


def set_allowed_lands(lands) -> None:
    """Restrict which trees the current user can see (worker scoping)."""
    global _allowed_lands, _trees_cache
    if lands is None or (isinstance(lands, (list, tuple)) and "*" in lands):
        _allowed_lands = None
    else:
        _allowed_lands = list(lands)
    _trees_cache = None


def _land_allowed(land: str) -> bool:
    if _allowed_lands is None:
        return True
    return (land or "") in _allowed_lands


def init_db() -> TinyDB:
    global _db, _storage_mode
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    _db = TinyDB(DB_PATH, storage=CachingMiddleware(JSONStorage), indent=4)
    _storage_mode = _detect_storage_mode()
    invalidate_cache()
    logger.info("Storage mode: %s", _storage_mode)
    return _db


def _detect_storage_mode() -> str:
    if LOCAL_ONLY:
        logger.info("LOCAL_ONLY is enabled; all data stays on this device")
        return "local"
    if os.environ.get("FARMTREE_STORAGE", "").strip().lower() != "firestore":
        return "local"
    try:
        if not fs_available():
            logger.warning("FARMTREE_STORAGE=firestore but no Firebase config is available")
            return "local"
        if fs_health_check():
            return "firestore"
        logger.warning(
            "FARMTREE_STORAGE=firestore but Firestore is unreachable; using local storage"
        )
    except Exception as ex:
        logger.warning("Firestore health check failed (%s); using local storage", ex)
    return "local"


def get_db() -> TinyDB:
    global _db
    if _db is None:
        _db = init_db()
    return _db


def _use_firestore() -> bool:
    return _storage_mode == "firestore"


def _flush_db() -> None:
    try:
        storage = get_db().storage
        if hasattr(storage, "flush"):
            storage.flush()
    except Exception as ex:
        logger.warning("Failed to flush local database: %s", ex)


def check_tree_code_unique_local(tree_code: str, exclude_id: int = None) -> bool:
    with _write_lock:
        table = get_db().table("trees")
        for t in table.all():
            if t.get("deleted"):
                continue
            if t.get("tree_code") == tree_code:
                if exclude_id is None or t.doc_id != exclude_id:
                    return False
    return True


def insert_tree(
    tree_code: str,
    kind: str,
    variety: str,
    latitude: str,
    longitude: str,
    status: str,
    notes: str,
    photos: list[str] | None = None,
    audio: str | None = None,
    land: str = "",
) -> int | str:
    if _use_firestore():
        result = insert_tree_firestore(tree_code, kind, variety, latitude, longitude, status, notes, photos, audio)
        if result:
            return result
        raise ValueError("Failed to insert tree to Firestore")
    with _write_lock:
        if not check_tree_code_unique_local(tree_code):
            raise ValueError(f"Tree code '{tree_code}' already exists")
        db = get_db()
        table = db.table("trees")
        visit = {
            "visit_dt": datetime.now().strftime("%Y/%m/%d %H:%M"),
            "status": status,
            "notes": notes,
            "photos": photos or [],
            "audio": audio or "",
        }
        doc = {
            "tree_code": tree_code,
            "kind": kind,
            "variety": variety,
            "latitude": latitude,
            "longitude": longitude,
            "land": land or "",
            "visits": [visit],
            # Sync metadata: uid matches this tree across devices, updated_at decides
            # which copy wins a conflict.
            "uid": _new_uid(),
            "updated_at": _now_iso(),
            "deleted": False,
        }
        doc_id = table.insert(doc)
        _flush_db()
        invalidate_cache()
        return doc_id


def add_visit(doc_id, status: str, notes: str, photos: list[str] | None = None, audio: str | None = None) -> None:
    if _use_firestore():
        add_visit_firestore(str(doc_id), status, notes, photos, audio)
        return
    with _write_lock:
        db = get_db()
        table = db.table("trees")
        tree = table.get(doc_id=doc_id)
        if tree is None or tree.get("deleted"):
            # A stale id (the tree was deleted here or pulled as a tombstone from
            # another device) must not write into a hidden record.
            logger.warning("Ignoring a visit for a tree that no longer exists (%s)", doc_id)
            return
        visit = {
            "visit_dt": datetime.now().strftime("%Y/%m/%d %H:%M"),
            "status": status,
            "notes": notes,
            "photos": photos or [],
            "audio": audio or "",
        }
        visits = tree.get("visits", [])
        visits.append(visit)
        table.update({"visits": visits, "updated_at": _now_iso()}, doc_ids=[doc_id])
        _flush_db()
        invalidate_cache()


def update_tree(
    doc_id,
    tree_code: str | None = None,
    kind: str | None = None,
    variety: str | None = None,
    latitude: str | None = None,
    longitude: str | None = None,
    land: str | None = None,
) -> None:
    if _use_firestore():
        update_tree_firestore(str(doc_id), tree_code, kind, variety, latitude, longitude)
        return
    with _write_lock:
        db = get_db()
        table = db.table("trees")
        tree = table.get(doc_id=doc_id)
        if tree is None or tree.get("deleted"):
            logger.warning("Ignoring an edit for a tree that no longer exists (%s)", doc_id)
            return
        if tree_code and not check_tree_code_unique_local(tree_code, exclude_id=doc_id):
            raise ValueError(f"Tree code '{tree_code}' already exists")
        updates = {}
        if tree_code is not None:
            updates["tree_code"] = tree_code
        if kind is not None:
            updates["kind"] = kind
        if variety is not None:
            updates["variety"] = variety
        if latitude is not None:
            updates["latitude"] = latitude
        if longitude is not None:
            updates["longitude"] = longitude
        if land is not None:
            updates["land"] = land
        if updates:
            updates["updated_at"] = _now_iso()
            table.update(updates, doc_ids=[doc_id])
            _flush_db()
            invalidate_cache()


def update_tree_status(doc_id, status: str) -> None:
    if _use_firestore():
        update_tree_status_firestore(str(doc_id), status)
        return
    with _write_lock:
        db = get_db()
        table = db.table("trees")
        tree = table.get(doc_id=doc_id)
        if tree is None or tree.get("deleted"):
            logger.warning("Ignoring a status change for a tree that no longer exists (%s)", doc_id)
            return
        visit = {
            "visit_dt": datetime.now().strftime("%Y/%m/%d %H:%M"),
            "status": status,
            "notes": "",
            "photos": [],
        }
        visits = tree.get("visits", [])
        visits.append(visit)
        table.update({"visits": visits, "updated_at": _now_iso()}, doc_ids=[doc_id])
        _flush_db()
        invalidate_cache()


def delete_tree(doc_id) -> list[str]:
    if _use_firestore():
        delete_tree_firestore(str(doc_id))
        return []
    photo_paths = []
    with _write_lock:
        db = get_db()
        table = db.table("trees")
        tree = table.get(doc_id=doc_id)
        if tree is None:
            # Already gone (deleted on another device and pulled as a tombstone):
            # nothing to do, and no KeyError from updating a missing row.
            return photo_paths
        for visit in tree.get("visits", []):
            for photo in visit.get("photos", []):
                photo_paths.append(photo)
        if tree.get("deleted"):
            return photo_paths
        # A tombstone, not a removal: the row has to survive so the next sync can
        # tell the other devices this tree was deleted instead of re-uploading it.
        table.update(
            {
                "deleted": True,
                "updated_at": _now_iso(),
                "uid": tree.get("uid") or _new_uid(),
                "visits": [],
            },
            doc_ids=[doc_id],
        )
        _flush_db()
        invalidate_cache()
    return photo_paths


def get_tree(doc_id) -> dict | None:
    if _use_firestore():
        return get_tree_firestore(str(doc_id))
    db = get_db()
    table = db.table("trees")
    tree = table.get(doc_id=doc_id)
    if tree and not tree.get("deleted"):
        tree = dict(tree)
        tree["id"] = doc_id
        return tree
    return None


def get_all_trees() -> list[dict]:
    if _use_firestore():
        return get_all_trees_firestore()
    with _write_lock:
        table = get_db().table("trees")
        # Deleted trees stay on disk as tombstones (so the deletion reaches the
        # other devices) but must never show up in the app.
        result = [_enrich_tree(t) for t in table.all() if not t.get("deleted") and _land_allowed(t.get("land", ""))]
    result.sort(key=lambda x: x.get("last_visit_dt", ""), reverse=True)
    return result


def search_trees(query: str = "") -> list[dict]:
    if _use_firestore():
        return search_trees_firestore(query)
    terms = []
    for term in query.strip().split("|"):
        t = term.strip()
        if t:
            terms.append(t.lower())
    if not terms:
        return list(_cached_trees())
    result = []
    for tree in _cached_trees():
        visits = tree.get("visits", [])
        all_found = True
        for term in terms:
            found = (
                term in (tree.get("kind") or "").lower()
                or term in (tree.get("variety") or "").lower()
                or term in (tree.get("tree_code") or "").lower()
                or any(
                    term in (v.get("notes", "") or "").lower()
                    or term in (v.get("status", "") or "").lower()
                    for v in visits
                )
            )
            if not found:
                all_found = False
                break
        if not all_found:
            continue
        result.append(tree)
    return result


def invalidate_cache():
    global _trees_cache
    _trees_cache = None


def _cached_trees() -> list[dict]:
    """All trees, read once per invalidate so list, search and stats share a read."""
    global _trees_cache
    if _trees_cache is None:
        _trees_cache = get_all_trees()
    return _trees_cache


def _enrich_tree(tree) -> dict:
    doc_id = tree.doc_id
    d = dict(tree)
    d["id"] = doc_id
    visits = d.get("visits", [])
    if visits:
        last = visits[-1]
        d.update(
            last_status=last.get("status", ""),
            last_photo=(last.get("photos") or [""])[0],
            last_notes=last.get("notes", ""),
            last_visit_dt=last.get("visit_dt", ""),
        )
    else:
        d.update(last_status="", last_photo="", last_notes="", last_visit_dt="")
    return d


def get_trees_slice(start: int = 0, limit: int = 1000) -> list[dict]:
    trees = _cached_trees()
    total = len(trees)
    end = min(start + limit, total)
    return trees[start:end]


def count_trees() -> int:
    return len(_cached_trees())


def count_visits() -> int:
    """Visits stored on this device, across every tree that is not deleted."""
    return sum(len(t.get("visits") or []) for t in _cached_trees())


def sync_snapshot() -> list[dict]:
    """Every stored record (tombstones included), ready to compare with the cloud."""
    if _use_firestore():
        return []
    ensure_sync_fields()
    with _write_lock:
        records = []
        for doc in get_db().table("trees").all():
            rec = dict(doc)
            rec.pop("id", None)
            records.append(rec)
    return records


def _free_code(base: str, taken: set[str]) -> str:
    """First unused ``<code>-2``, ``-3``... derived from a colliding tree code."""
    base = (base or "").strip() or "TREE"
    if base not in taken:
        taken.add(base)
        return base
    number = 2
    while f"{base}-{number}" in taken:
        number += 1
    new_code = f"{base}-{number}"
    taken.add(new_code)
    return new_code


def apply_sync_records(records: list[dict]) -> int:
    """Write cloud records into the local file, in place where the uid is known.

    A pulled record can carry a tree code another device already uses for a
    different tree (both were created independently). The uniqueness check that
    guards the UI cannot run here, so the collision is resolved the same way on
    every device: the older copy is re-coded as ``<code>-2`` and stamped, which
    also pushes that rename back up on the next sync.
    """
    if _use_firestore():
        return 0
    applied = 0
    with _write_lock:
        table = get_db().table("trees")
        docs = table.all()
        by_uid = {}
        code_owner = {}
        taken = set()
        for doc in docs:
            uid = doc.get("uid")
            if uid:
                by_uid[uid] = doc.doc_id
            code = doc.get("tree_code")
            if code:
                taken.add(code)
                if not doc.get("deleted"):
                    code_owner[code] = {
                        "uid": uid,
                        "doc_id": doc.doc_id,
                        "updated_at": doc.get("updated_at"),
                    }

        for record in records:
            rec = {k: v for k, v in record.items() if k not in ("_id", "id")}
            uid = rec.get("uid")
            if not uid or not rec.get("tree_code"):
                logger.warning("Skipping a cloud record without a uid or tree_code")
                continue

            if not rec.get("deleted"):
                owner = code_owner.get(rec["tree_code"])
                if owner is not None and owner.get("uid") != uid:
                    if _stamp_of(rec) >= _stamp_of(owner):
                        renamed = _free_code(rec["tree_code"], taken)
                        table.update(
                            {"tree_code": renamed, "updated_at": _now_iso()},
                            doc_ids=[owner["doc_id"]],
                        )
                        logger.info(
                            "Renamed local tree %s to %s to keep cloud code %s",
                            owner["doc_id"], renamed, rec["tree_code"],
                        )
                        code_owner.pop(rec["tree_code"], None)
                    else:
                        rec["tree_code"] = _free_code(rec["tree_code"], taken)
                        rec["updated_at"] = _now_iso()

            doc_id = by_uid.get(uid)
            if doc_id is None:
                doc_id = table.insert(rec)
                by_uid[uid] = doc_id
            else:
                table.update(rec, doc_ids=[doc_id])
            if rec.get("deleted"):
                code_owner.pop(rec.get("tree_code"), None)
            else:
                code_owner[rec["tree_code"]] = {
                    "uid": uid,
                    "doc_id": doc_id,
                    "updated_at": rec.get("updated_at"),
                }
            applied += 1

        if applied:
            _flush_db()
            invalidate_cache()
    return applied


def export_backup_bytes() -> bytes:
    """The local database file, ready to hand to a file-save dialog."""
    _flush_db()
    try:
        with open(DB_PATH, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return json.dumps({"_default": {}, "trees": {}}).encode("utf-8")


def import_backup_bytes(data: bytes) -> int:
    """Restore a backup file in place and return the number of restored trees.

    The current database is copied to data/backups/ first, so a wrong file can be
    undone without losing the trees that were on the device.

    Two transformations keep the restore compatible with cloud sync:

    * tombstones in the backup are dropped — restoring one would delete the tree
      on every other device at the next sync;
    * every restored record is stamped *now*, because the restore is the newest
      write. Without that, a newer remote tombstone wins the merge and the trees
      the user just restored vanish again on the next sync.
    """
    global _db
    try:
        payload = json.loads(data.decode("utf-8"))
    except Exception as ex:
        raise ValueError(f"Not a valid backup file: {ex}")
    if not isinstance(payload, dict) or "trees" not in payload:
        raise ValueError("Backup file has no trees table")
    trees = payload.get("trees")
    if not isinstance(trees, dict):
        raise ValueError("Backup trees table is malformed")

    restored = {}
    for key, doc in trees.items():
        if not isinstance(doc, dict) or "tree_code" not in doc:
            raise ValueError("Backup contains a tree record without a tree_code")
        if doc.get("deleted"):
            continue
        clean = dict(doc)
        clean.pop("id", None)
        clean["uid"] = clean.get("uid") or _new_uid()
        clean["updated_at"] = _now_iso()
        restored[key] = clean
    payload["trees"] = restored
    data = json.dumps(payload, indent=4, ensure_ascii=False).encode("utf-8")

    with _write_lock:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        if os.path.exists(DB_PATH):
            os.makedirs(BACKUP_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.copy2(DB_PATH, os.path.join(BACKUP_DIR, f"pre-restore_{stamp}.json"))

        try:
            _db.close()
        except Exception:
            pass
        _db = None

        fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(DB_PATH), prefix=".restore_", suffix=".json")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp_path, DB_PATH)
        except Exception:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

        init_db()
    return len(restored)


def copy_photo_to_storage(src_path: str) -> str:
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    ext = os.path.splitext(src_path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    filename = f"{uuid.uuid4().hex}_{datetime.now().strftime('%y%m%d%H%M')}{ext}"
    dst_path = os.path.join(PHOTOS_DIR, filename)
    try:
        shutil.copy2(src_path, dst_path)
    except Exception as ex:
        logger.error("Failed to copy photo %s -> %s: %s", src_path, dst_path, ex)
    return dst_path


def photo_to_base64(src_path: str, max_size: int = 800) -> str:
    try:
        from PIL import Image as PILImage
        from io import BytesIO
        img = PILImage.open(src_path)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.thumbnail((max_size, max_size), PILImage.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=75, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except ImportError:
        with open(src_path, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    except Exception as ex:
        logger.error("Failed to convert photo to base64: %s", ex)
        return ""


def audio_to_base64(src_path: str) -> str:
    try:
        with open(src_path, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    except Exception as ex:
        logger.error("Failed to convert audio to base64: %s", ex)
        return ""
