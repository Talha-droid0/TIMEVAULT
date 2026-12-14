"""TimeVault's database and file operations."""

import hashlib
import os
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

DEFAULT_VAULT = Path(__file__).resolve().parent / "vault"
VAULT = DEFAULT_VAULT
db = None
db_lock = threading.Lock()
# Restore calls backup_file, so the same thread may need this lock twice.
file_lock = threading.RLock()


def init_vault(folder=DEFAULT_VAULT):
    global db, VAULT
    VAULT = Path(folder).resolve()
    (VAULT / "backups").mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(VAULT / "timevault.db", check_same_thread=False)
    db.row_factory = sqlite3.Row
    with db_lock, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS versions (
                id INTEGER PRIMARY KEY, file_path TEXT, backup_name TEXT,
                sha256 TEXT, size INT, mtime REAL, mode INT,
                event TEXT CHECK(event IN ('created','modified','deleted','restored')),
                created_at TEXT
            )
        """)


def ignored(path):
    path = Path(path).absolute()
    return (path == VAULT or VAULT in path.parents
            or ".git" in path.parts or "__pycache__" in path.parts
            or path.name.endswith((".tmp", "~", ".swp")))


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _insert(path, event, name, digest, size, mtime, mode):
    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    with db_lock, db:
        db.execute("""
            INSERT INTO versions
            (file_path, event, backup_name, sha256, size, mtime, mode, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (str(path), event, name, digest, size, mtime, mode, now))


def _reuse(path, event, row):
    # Deletion and recovery point to an existing copy.
    _insert(path, event, row["backup_name"], row["sha256"],
            row["size"], row["mtime"], row["mode"])


def _latest(path):
    with db_lock:
        return db.execute("SELECT * FROM versions WHERE file_path=? ORDER BY id DESC LIMIT 1",
                          (str(path),)).fetchone()


def backup_file(path, event):
    path = Path(path).absolute()
    if ignored(path) or path.is_symlink() or not path.is_file():
        return
    with file_lock:
        info = path.stat()
        digest = sha256_of(path)
        last = _latest(path)
        if last and last["sha256"] == digest:
            # An identical recreation still needs to clear the deleted flag.
            if last["event"] == "deleted":
                _reuse(path, "created", last)
            return

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        name = f"{stamp}_{digest[:8]}_{path.name}"
        copy = VAULT / "backups" / name
        shutil.copyfile(path, copy)
        # The editor might have saved again while we were copying.
        if sha256_of(copy) != digest:
            copy.unlink()
            raise OSError(f"File changed during backup: {path}")
        _insert(path, event, name, digest, info.st_size, info.st_mtime, info.st_mode)


def record_deleted(path):
    path = Path(path).absolute()
    if ignored(path):
        return
    with file_lock:
        last = _latest(path)
        if last and last["event"] != "deleted":
            _reuse(path, "deleted", last)


def get_history(path):
    with db_lock:
        return db.execute("SELECT * FROM versions WHERE file_path=? ORDER BY id DESC",
                          (str(Path(path).absolute()),)).fetchall()


def get_tracked_files():
    with db_lock:
        return db.execute("""
            SELECT file_path, event='deleted' AS deleted FROM versions
            WHERE id IN (SELECT MAX(id) FROM versions GROUP BY file_path)
            ORDER BY file_path
        """).fetchall()


def restore_version(version_id, target=None):
    with file_lock:
        with db_lock:
            row = db.execute("SELECT * FROM versions WHERE id=?", (version_id,)).fetchone()
        if row is None:
            raise ValueError("Version not found")
        source = VAULT / "backups" / row["backup_name"]
        if not source.is_file() or sha256_of(source) != row["sha256"]:
            raise ValueError("backup corrupted")

        path = Path(target or row["file_path"]).absolute()
        if ignored(path) or path.is_symlink() or VAULT in path.resolve().parents:
            raise ValueError("Cannot restore into an ignored path or symbolic link")
        if path.exists():
            backup_file(path, "modified")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
        os.chmod(path, row["mode"])
        os.utime(path, (row["mtime"], row["mtime"]))
        _reuse(path, "restored", row)


def verify_all():
    with db_lock:
        copies = db.execute("SELECT DISTINCT backup_name, sha256 FROM versions").fetchall()
    bad = []
    for name, expected in copies:
        try:
            if sha256_of(VAULT / "backups" / name) != expected:
                bad.append(name)
        except OSError:
            bad.append(name)
    return bad


def scan_folder(folder):
    # Continue past unreadable files and report the errors after scanning.
    errors = []
    for root, dirs, files in os.walk(folder, onerror=errors.append):
        # Prune ignored directories before os.walk descends into them.
        dirs[:] = [d for d in dirs if not ignored(Path(root) / d)]
        for name in files:
            try:
                backup_file(Path(root) / name, "created")
            except FileNotFoundError:
                pass  # The file disappeared during the scan.
            except OSError as error:
                errors.append(error)
    if errors:
        raise OSError(f"{len(errors)} scan error(s). First error: {errors[0]}")
