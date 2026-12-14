"""Run with python test_core.py. The real vault is never opened."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import core


def test_core():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "notes.bin"
        core.init_vault(Path(folder) / "vault")
        try:
            old = b"first draft\x00\xff\r\n"
            path.write_bytes(old)
            assert core.sha256_of(path) == hashlib.sha256(old).hexdigest()
            print("PASS: SHA-256 matches")

            core.backup_file(path, "created")
            core.backup_file(path, "modified")
            assert len(core.get_history(path)) == 1
            print("PASS: unchanged file skipped")

            path.write_bytes(b"second draft")
            core.backup_file(path, "modified")
            latest, first = core.get_history(path)
            assert latest["event"] == "modified"
            assert latest["sha256"] != first["sha256"]
            print("PASS: modification created a new version")

            path.unlink()
            core.record_deleted(path)
            assert core.get_history(path)[0]["event"] == "deleted"
            assert core.get_tracked_files()[0]["deleted"]
            print("PASS: deletion recorded")

            core.restore_version(first["id"])
            assert path.read_bytes() == old
            assert core.get_history(path)[0]["event"] == "restored"
            print("PASS: restored bytes match the original")
        finally:
            core.db.close()


if __name__ == "__main__":
    test_core()
