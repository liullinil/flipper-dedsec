"""Firmware installation from the Uplink tray, using the stock Bluetooth profile."""
import asyncio
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from . import firmware_ota as ota


class FirmwareWindow:
    def __init__(self, ui):
        self.ui = ui
        self.window = tk.Toplevel(ui.root)
        self.window.title("DedSec Uplink · Firmware OTA")
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.installing = False
        self.devices = []
        self.path = None
        panel = ttk.Frame(self.window, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Return to the Flipper home screen. In Windows Bluetooth settings,\n"
                  "pair “Flipper …” using the PIN on its screen, then scan.").grid(
                      row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        self.target = ttk.Combobox(panel, width=40, state="readonly")
        self.target.grid(row=1, column=0, sticky="ew")
        self.scan_button = ttk.Button(panel, text="Scan", command=self.scan)
        self.scan_button.grid(row=1, column=1, padx=(6, 0))
        self.source = tk.StringVar(value="Latest DedSec firmware on GitHub")
        ttk.Label(panel, textvariable=self.source, wraplength=290).grid(row=2, column=0, sticky="w")
        ttk.Button(panel, text="Choose .tgz…", command=self.choose).grid(row=2, column=1, pady=8)
        self.status = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.status, wraplength=370).grid(
            row=3, column=0, columnspan=2, sticky="w")
        self.install_button = ttk.Button(panel, text="Install and reboot Flipper", command=self.install)
        self.install_button.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.scan()

    def close(self):
        # Keeping the progress window alive also keeps its worker callbacks valid.
        if self.installing:
            self.window.withdraw()
        else:
            self.window.destroy()

    def show(self):
        self.window.deiconify()
        self.window.lift()

    def choose(self):
        if self.installing:
            return
        name = filedialog.askopenfilename(parent=self.window, filetypes=[
            ("Flipper firmware update", "*.tgz *.tar.gz")])
        if name:
            self.path = Path(name)
            self.source.set(self.path.name)

    def scan(self):
        self.scan_button.state(["disabled"])
        self.install_button.state(["disabled"])
        self.target.set("")
        self.status.set("Looking for paired Flippers…")

        def finish(devices, message):
            if not self.window.winfo_exists():
                return
            self.devices = devices
            self.target["values"] = [f"{dev.name or 'Flipper'}   {dev.address}" for dev in devices]
            if devices:
                self.target.current(0)
                self.install_button.state(["!disabled"])
            self.scan_button.state(["!disabled"])
            self.status.set(message)

        def run():
            try:
                devices = asyncio.run(ota.discover())
                self.ui.call(finish, devices, "Select the Flipper to update." if devices
                             else "No PIN-paired Flipper is advertising its stock Bluetooth profile.")
            except Exception as exc:
                self.ui.call(finish, [], str(exc))
        threading.Thread(target=run, name="firmware-scan", daemon=True).start()

    def install(self):
        from tkinter import messagebox

        index = self.target.current()
        if self.installing or index < 0:
            return
        device = self.devices[index]
        if not messagebox.askokcancel("Install Flipper firmware",
                f"Install {self.source.get()} on {device.name} ({device.address})?\n"
                "The Flipper will reboot after verifying the upload.", parent=self.window):
            return
        self.installing = True
        self.install_button.state(["disabled"])
        self.scan_button.state(["disabled"])
        self.target.state(["disabled"])
        self.status.set("Reading firmware package…")
        path = self.path

        def finish(message):
            self.installing = False
            self.install_button.state(["!disabled"])
            self.scan_button.state(["!disabled"])
            self.target.state(["!disabled", "readonly"])
            self.status.set(message)
            self.show()

        def run():
            try:
                if path:
                    with path.open("rb") as source:
                        data = source.read(ota.MAX_BUNDLE + 1)
                else:
                    data = ota.release_package()
                package = ota.Package(data)
                last = ""
                def progress(text):
                    nonlocal last
                    if text != last:
                        self.ui.call(self.status.set, text)
                        last = text
                progress(f"Connecting to install {package.version}…")
                asyncio.run(ota.install(device, package, progress))
                self.ui.call(finish, "Flipper rebooted. Follow installation on its screen.")
            except Exception as exc:
                self.ui.call(finish, f"Update stopped: {exc or type(exc).__name__}")
        threading.Thread(target=run, name="firmware-install", daemon=True).start()
