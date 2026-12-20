#!/bin/bash
set -eu -o pipefail
python_bin=${1:-python3}
"$python_bin" -B test_core.py | tee /dev/stderr | diff -u tests/expected.txt -
"$python_bin" -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import core
with TemporaryDirectory() as d:
    path = Path(d) / "notes.txt"
    core.init_vault(Path(d) / "vault")
    path.write_bytes(Path("samples/notes.txt").read_bytes())
    core.backup_file(path, "created")
    first = core.get_history(path)[0]
    path.write_bytes(Path("tests/edit.txt").read_bytes())
    core.restore_version(first["id"])
    assert path.read_bytes() == Path("samples/restored.txt").read_bytes()
    assert len(core.get_history(path)) == 3
    assert core.verify_all() == []
    core.db.close()
    print("PASS: sample recovery and integrity")
PY
