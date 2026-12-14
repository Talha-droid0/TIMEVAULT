import tkinter as tk
from tkinter import messagebox

import core
from gui import TimeVault


if __name__ == "__main__":
    root = tk.Tk()
    try:
        core.init_vault()
        TimeVault(root)
        root.mainloop()
    except Exception as error:
        messagebox.showerror("TimeVault", str(error))
    finally:
        if core.db is not None:
            core.db.close()
