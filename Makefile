PYTHON ?= python3
.PHONY: check test run
check:
	$(PYTHON) -m py_compile core.py watcher.py gui.py main.py
	$(PYTHON) -c "import tkinter, watchdog, sqlite3"
test:
	bash tests/run.sh $(PYTHON)
run: check
	$(PYTHON) main.py
