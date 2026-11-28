"""Local DuckyScript editor and USB file transfer for the Uplink tray."""

from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import dedsec_ui as theme
from . import script_library as library


class ScriptWindow:
    def __init__(self, ui):
        self.ui = ui
        self.window = tk.Toplevel(ui.root)
        self.window.title("DedSec Uplink · Script library")
        self.window.minsize(720, 380)
        self.window.configure(bg=theme.BG)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Control-s>", self._save_shortcut)
        self.folder = None
        self.current = None
        self.paths = []
        self.ports = []
        self.sending = False
        self.original = ("", "")
        self.name = tk.StringVar(self.window)
        self.status = tk.StringVar(self.window)

        panel = tk.Frame(self.window, bg=theme.BG, padx=14, pady=12)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(1, weight=1)
        tk.Label(panel, text="Script library", bg=theme.BG, fg=theme.CYAN,
                 font=("Segoe UI", 13, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.name_entry = theme.entry(panel, variable=self.name)
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=(0, 6))

        files = tk.Frame(panel, bg=theme.PANEL)
        files.grid(row=1, column=0, sticky="nsew")
        self.listbox = tk.Listbox(files, width=24, exportselection=False, borderwidth=0,
                                  bg=theme.PANEL, fg=theme.TEXT, selectbackground=theme.CYAN,
                                  selectforeground=theme.BG, font=(theme.MONO, 10),
                                  highlightthickness=1, highlightbackground=theme.LINE)
        scroll = ttk.Scrollbar(files, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._select_file)

        editor_frame = tk.Frame(panel, bg=theme.BG)
        editor_frame.grid(row=1, column=1, sticky="nsew", padx=(12, 0))
        self.editor = tk.Text(editor_frame, width=60, height=15, undo=True, wrap="none",
                              background=theme.FIELD, foreground=theme.TEXT,
                              insertbackground=theme.CYAN, selectbackground=theme.LINE,
                              font=(theme.MONO, 11), padx=8, pady=6)
        xscroll = ttk.Scrollbar(editor_frame, orient="horizontal", command=self.editor.xview)
        yscroll = ttk.Scrollbar(editor_frame, command=self.editor.yview)
        self.editor.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        xscroll.pack(side="bottom", fill="x")
        yscroll.pack(side="right", fill="y")
        self.editor.pack(fill="both", expand=True)

        actions = tk.Frame(panel, bg=theme.BG)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 5))
        for label, command in (("New", self.new), ("Import .txt…", self.import_file), ("Save", self.save)):
            ttk.Button(actions, text=label, command=command).pack(side="left", padx=(0, 4))
        self.send_button = ttk.Button(actions, text="Save and send", command=self.send)
        self.send_button.pack(side="right")
        ttk.Button(actions, text="Refresh USB", command=self.refresh_usb).pack(side="right", padx=4)
        self.target = ttk.Combobox(actions, width=24, state="readonly")
        self.target.pack(side="right")
        tk.Label(panel, textvariable=self.status, anchor="w", justify="left",
                 bg=theme.BG, fg=theme.DIM, font=(theme.MONO, 9)).grid(
                     row=3, column=0, columnspan=2, sticky="ew")
        self._load_editor(None, "", "")
        self.refresh_usb()
        try:
            self.folder = library.library_dir()
            self._reload_files()
            if self.paths:
                self._open_file(self.paths[0])
        except (ValueError, OSError) as exc:
            self.status.set(f"Cannot open script library: {exc}")

    def show(self):
        self.window.deiconify()
        self.window.lift()

    def _text(self):
        return self.editor.get("1.0", "end-1c").replace("\r\n", "\n").replace("\r", "\n")

    def _load_editor(self, path, name, text):
        self.current = path
        self.name.set(name)
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", text)
        self.editor.edit_reset()
        self.original = (name, text)
        self._highlight()

    def _highlight(self):
        self.listbox.selection_clear(0, "end")
        if self.current in self.paths:
            index = self.paths.index(self.current)
            self.listbox.selection_set(index)
            self.listbox.see(index)

    def _reload_files(self):
        self.paths = sorted((p for p in self.folder.iterdir() if p.suffix.lower() == ".txt" and p.is_file()),
                            key=lambda p: p.name.casefold())
        self.listbox.delete(0, "end")
        for path in self.paths:
            self.listbox.insert("end", path.name)
        self._highlight()

    def _open_file(self, path):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            self.status.set(f"Cannot open {path.name}: {exc}")
            self._highlight()
            return
        self._load_editor(path, path.name, text)

    def _can_leave(self):
        if (self.name.get(), self._text()) == self.original:
            return True
        answer = messagebox.askyesnocancel("Script library", "Save changes before continuing?",
                                          parent=self.window)
        return answer is False or (answer is True and self.save())

    def _select_file(self, _event):
        indices = self.listbox.curselection()
        if not indices:
            return
        selected = self.paths[indices[0]]
        if selected == self.current:
            return
        if self._can_leave():
            self._open_file(selected)
        else:
            self._highlight()

    def new(self):
        if self._can_leave():
            self._load_editor(None, "", "")
            self.name_entry.focus_set()
            self.status.set("Enter a filename and edit your script.")

    def import_file(self):
        filename = filedialog.askopenfilename(title="Import a DuckyScript", parent=self.window,
                                              filetypes=[("DuckyScript text", "*.txt")])
        if not filename:
            return
        path = Path(filename)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            self.status.set(f"Cannot import {path.name}: {exc}")
            return
        if self._can_leave():
            self._load_editor(None, path.name, text)
            self.original = ("", "")
            self.status.set("Imported into the editor. Save to keep it in the library.")
            self.save()

    def save(self):
        try:
            if self.folder is None:
                self.folder = library.library_dir()
            path = self.folder / library.script_name(self.name.get())
            text = self._text()
            if path.is_file() and (path != self.current or
                                   path.read_text(encoding="utf-8-sig") != self.original[1]):
                if not messagebox.askyesno("Script library", f"Replace the saved file {path.name}?",
                                           parent=self.window):
                    return False
            self.current = library.save_script(self.folder, path.name, text)
            self.name.set(self.current.name)
            self.original = (self.current.name, text)
            self._reload_files()
            self.status.set(f"Saved {self.current.name}")
            return True
        except (OSError, ValueError) as exc:
            self.status.set(f"Could not save: {exc}")
            return False

    def _save_shortcut(self, _event):
        self.save()
        return "break"

    def refresh_usb(self):
        if self.sending:
            return
        previous = self.target.get()
        try:
            self.ports = library.usb_devices()
        except OSError as exc:
            self.ports = []
            self.status.set(f"USB scan failed: {exc}")
        else:
            self.status.set("Select a Flipper to receive the script." if self.ports else
                            "Connect your Flipper by USB, then select Refresh USB.")
        values = [f"{port.serial_number or 'Flipper'} ({port.device})" for port in self.ports]
        self.target["values"] = values
        self.target.set(previous if previous in values else "")
        if len(values) == 1:
            self.target.current(0)
        self.send_button.state(["!disabled"] if values else ["disabled"])

    def send(self):
        index = self.target.current()
        if self.sending:
            return
        if index < 0:
            self.status.set("Select the destination Flipper.")
            return
        if not self.save():
            return
        port = self.ports[index].device
        name, text = self.original
        self.sending = True
        self.send_button.state(["disabled"])
        self.target.state(["disabled"])
        self.status.set(f"Sending {name} to {port}…")

        def worker():
            try:
                destination = library.send_script(port, name, text.encode("utf-8"))
                message = f"Saved to {destination}. Open it from Bad USB on the Flipper."
            except Exception as exc:
                message = f"USB transfer failed: {exc}"
            self.ui.call(self._sent, message)

        threading.Thread(target=worker, daemon=True, name="script-transfer").start()

    def _sent(self, message):
        self.sending = False
        self.send_button.state(["!disabled"])
        self.target.state(["!disabled", "readonly"])
        self.status.set(message)

    def close(self):
        if self.sending:
            self.window.withdraw()
        elif self._can_leave():
            self.window.destroy()
