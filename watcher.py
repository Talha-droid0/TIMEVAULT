"""Collect file events quickly and do disk work on a separate thread."""

import queue
import threading
import time

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

import core


class Handler(FileSystemEventHandler):
    def __init__(self, events):
        self.events = events

    def on_any_event(self, event):
        if event.is_directory:
            return
        kind = event.event_type
        if kind == "moved":
            self.events.put((event.src_path, "deleted"))
            self.events.put((event.dest_path, "created"))
        elif kind in ("created", "modified", "deleted"):
            self.events.put((event.src_path, kind))


class Watcher:
    def __init__(self, on_error=print):
        self.on_error = on_error
        self.observer = None

    def start(self, folder):
        if self.observer:
            return
        self.events = queue.Queue()
        observer = Observer()
        observer.daemon = True
        observer.schedule(Handler(self.events), str(folder), recursive=True)
        observer.start()
        self.observer = observer
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def stop(self):
        if self.observer:
            self.observer.stop()
            self.observer.join()
            self.events.put(None)  # Flush any pending saves before exiting.
            self.worker.join()
            self.observer = None

    def _work(self):
        pending = {}
        while True:
            try:
                item = self.events.get(timeout=0.1)
            except queue.Empty:
                item = ()
            if item:
                path, event = item
                if not core.ignored(path):
                    # A new file often produces several modified events too.
                    if event == "modified" and path in pending:
                        if pending[path][0] == "created":
                            event = "created"
                    pending[path] = (event, time.monotonic() + 1)

            for path, (event, deadline) in list(pending.items()):
                if item is not None and time.monotonic() < deadline:
                    continue
                del pending[path]
                try:
                    if event == "deleted":
                        core.record_deleted(path)
                    else:
                        core.backup_file(path, event)
                except Exception as error:
                    self.on_error(str(error))
            if item is None:
                return
