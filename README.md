# TimeVault
Python 3 desktop app for automatic file versioning, integrity checks and recovery.

**[20-page technical report](docs/Report.pdf) · [Presentation](docs/Slides.pdf) · [Demo](docs/Demo.mp4) · [All deliverables](docs/README.md)**
1. Install Python 3 with Tkinter (Debian/Ubuntu package `python3-tk`). In the project directory run `python3 -m pip install -r requirements.txt` in a virtual environment.
2. Run `python3 main.py`. Choose **Add Folder**, select a directory and press **Start**. Save a changed file and wait for the history to refresh.
3. Select a file and revision, then **Restore Selected Version**. **Verify Integrity** checks the saved copies. Keep the local `vault/` private.
4. Run `make check` and `make test` or use `python3 test_core.py` for the core tests.

Team — Talha Fawwad (core), Shehbaz Butt (monitoring and tests), Mughees-Ur-Rehman (GUI and documentation).
