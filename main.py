from __future__ import annotations

import sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from autostation.db import Database
from autostation.gui import AutoStationApp


def application_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def main() -> None:
    try:
        db_path = application_directory() / "autostation.db"
        database = Database(db_path)
        app = AutoStationApp(database, db_path)
        app.mainloop()
    except Exception as exc:
        try:
            messagebox.showerror("Помилка запуску", f"Не вдалося запустити АС 'Автостанція'.\n\n{exc}")
        except tk.TclError:
            print(f"Не вдалося запустити АС 'Автостанція': {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
