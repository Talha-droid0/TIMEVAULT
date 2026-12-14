"""Tkinter interface. Only the main thread touches widgets."""

import queue
import threading
from tkinter import filedialog, messagebox, ttk

import core
from watcher import Watcher


class TimeVault:
    def __init__(self, root):
        self.root = root
        root.title("TimeVault")
        root.geometry("1000x520")
        self.folder = ""
        self.previous_files = None
        self.results = queue.Queue()
        self.watcher = Watcher(lambda error: self.results.put(("error", error)))
        self.busy = False
        self.closing = False

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        self.add = ttk.Button(top, text="Add Folder", command=self.choose)
        self.add.pack(side="left")
        self.status = ttk.Label(top, text="Stopped")
        self.status.pack(side="right", padx=10)
        self.toggle = ttk.Button(top, text="Start", command=self.monitor, state="disabled")
        self.toggle.pack(side="right")
        self.label = ttk.Label(top, text="No folder selected")
        self.label.pack(side="left", padx=10, fill="x", expand=True)

        bottom = ttk.Frame(root, padding=10)
        bottom.pack(side="bottom", fill="x")
        self.restore_button = ttk.Button(bottom, text="Restore Selected Version",
                                         command=self.restore)
        self.restore_button.pack(side="left")
        self.verify = ttk.Button(bottom, text="Verify Integrity",
                                 command=lambda: self.run("verify", core.verify_all))
        self.verify.pack(side="left", padx=8)
        ttk.Button(bottom, text="Refresh", command=self.refresh).pack(side="right")

        self.files = self.table(root, [("Tracked files", 380)])
        self.files.tag_configure("deleted", foreground="red")
        self.files.bind("<<TreeviewSelect>>", lambda event: self.show_history())
        self.history = self.table(root, [("Date / time", 165), ("Event", 85),
                                         ("Size (bytes)", 95), ("SHA-256", 95)])
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = lambda kind, error, trace: self.error(error)
        self.poll()
        self.auto_refresh()

    def table(self, parent, columns):
        frame = ttk.Frame(parent)
        frame.pack(side="left", expand=True, fill="both", padx=6)
        tree = ttk.Treeview(frame, columns=[name for name, width in columns],
                            show="headings", selectmode="browse")
        for name, width in columns:
            tree.heading(name, text=name)
            tree.column(name, width=width, minwidth=width)
        for direction, side, fill in [("vertical", "right", "y"), ("horizontal", "bottom", "x")]:
            view = tree.yview if direction == "vertical" else tree.xview
            bar = ttk.Scrollbar(frame, orient=direction, command=view)
            bar.pack(side=side, fill=fill)
            if direction == "vertical":
                tree.configure(yscrollcommand=bar.set)
            else:
                tree.configure(xscrollcommand=bar.set)
        tree.pack(expand=True, fill="both")
        return tree

    def error(self, error):
        messagebox.showerror("TimeVault", str(error))

    def choose(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder = folder
            self.label.config(text=folder)
            self.toggle.config(state="normal")

    def monitor(self):
        if self.watcher.observer:
            self.run("stop", self.watcher.stop)
        else:
            self.watcher.start(self.folder)
            self.status.config(text="Monitoring...")
            self.toggle.config(text="Stop")
            self.run("scan", core.scan_folder, self.folder)

    def restore(self):
        selection = self.history.selection()
        if not selection:
            self.error("Select a version to restore.")
            return
        self.run("restore", core.restore_version, int(selection[0]))

    def run(self, action, function, *args):
        # Send results back through a queue instead of calling Tk from a worker.
        def work():
            try:
                result = function(*args)
            except Exception as error:
                self.results.put(("error", str(error)))
                result = None
            self.results.put((action, result))

        self.busy = True
        for button in (self.add, self.toggle, self.verify, self.restore_button):
            button.config(state="disabled")
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        self.root.after(100, self.poll)
        try:
            action, result = self.results.get_nowait()
        except queue.Empty:
            return
        if action == "error":
            self.error(result)
            return

        self.busy = False
        if self.closing:
            self.close()
            return
        watching = self.watcher.observer is not None
        self.add.config(state="disabled" if watching else "normal")
        self.toggle.config(text="Stop" if watching else "Start",
                           state="normal" if self.folder else "disabled")
        self.status.config(text="Monitoring..." if watching else "Stopped")
        self.verify.config(state="normal")
        self.restore_button.config(state="normal")
        self.refresh()
        if action == "verify" and result is not None:
            if result:
                self.error("Corrupted or missing backups:\n" + "\n".join(result))
            else:
                messagebox.showinfo("TimeVault", "All backups passed verification.")

    def close(self):
        self.closing = True
        if not self.busy:
            if self.watcher.observer:
                self.run("stop", self.watcher.stop)
            else:
                self.root.destroy()

    def refresh(self):
        # Stable item IDs preserve selection and scroll position across updates.
        files = core.get_tracked_files()
        if files == self.previous_files:
            self.show_history()
            return
        self.previous_files = files
        for path, deleted in files:
            label = path + (" (deleted)" if deleted else "")
            tags = ("deleted",) if deleted else ()
            if self.files.exists(path):
                self.files.item(path, values=(label,), tags=tags)
            else:
                self.files.insert("", "end", iid=path, values=(label,), tags=tags)
        self.show_history()

    def show_history(self):
        selection = self.files.selection()
        if not selection:
            return
        rows = core.get_history(selection[0])
        ids = tuple(str(row["id"]) for row in rows)
        if ids == self.history.get_children():
            return
        old = self.history.selection()
        self.history.delete(*self.history.get_children())
        for row in rows:
            values = (row["created_at"], row["event"], row["size"], row["sha256"][:8])
            self.history.insert("", "end", iid=str(row["id"]), values=values)
        if old and old[0] in ids:
            self.history.selection_set(old[0])

    def auto_refresh(self):
        self.root.after(2000, self.auto_refresh)
        self.refresh()
