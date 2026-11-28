"""A local animation of Bluetooth pairing cards for the Uplink tray."""
import tkinter as tk

from . import dedsec_ui as theme


class PairingDemo:
    cards = (
        ("Studio headphones", "Audio", theme.CYAN),
        ("Arcade controller", "Gamepad", theme.MAGENTA),
        ("Pocket speaker", "Audio", theme.ORANGE),
        ("Travel keyboard", "Keyboard", theme.GREEN),
    )
    card_ms = 1600
    gap_ms = 220

    def __init__(self, ui):
        self.window = tk.Toplevel(ui.root)
        self.window.title("DedSec Uplink · Bluetooth demo")
        self.window.configure(bg=theme.BG)
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.timer = None
        self.index = 0

        body = tk.Frame(self.window, bg=theme.BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text="Bluetooth pairing demo", anchor="w", bg=theme.BG,
                 fg=theme.TEXT, font=("Segoe UI", 16, "bold")).pack(fill="x")
        tk.Label(body, text="Simulated devices in this window", anchor="w", bg=theme.BG,
                 fg=theme.DIM, font=(theme.MONO, 9)).pack(fill="x", pady=(0, 12))

        self.canvas = tk.Canvas(body, width=340, height=94, bg=theme.PANEL,
                                highlightthickness=1, highlightbackground=theme.LINE)
        self.canvas.pack()
        footer = tk.Frame(body, bg=theme.BG)
        footer.pack(fill="x", pady=(12, 0))
        self.status = tk.Label(footer, text="Ready", anchor="w", bg=theme.BG, fg=theme.DIM,
                               font=(theme.MONO, 10))
        self.status.pack(side="left")
        self.toggle = tk.Button(footer, text="Start demo", command=self.start, width=11,
                                bg=theme.FIELD, fg=theme.CYAN, activebackground=theme.HOVER,
                                activeforeground=theme.TEXT, relief="flat",
                                font=(theme.MONO, 10, "bold"))
        self.toggle.pack(side="right")
        self._draw_card()

    def _draw_card(self):
        name, kind, color = self.cards[self.index]
        c = self.canvas
        c.delete("all")
        c.create_rectangle(0, 0, 4, 94, fill=color, outline="")
        # The Bluetooth glyph is built from a continuous line on the demo card.
        c.create_oval(20, 21, 72, 73, fill=theme.FIELD, outline=color)
        c.create_line(37, 57, 54, 39, 45, 30, 45, 64, 54, 55, 37, 37,
                      fill=color, width=2)
        c.create_text(89, 21, anchor="w", text="PAIRING REQUEST", fill=color,
                      font=(theme.MONO, 9, "bold"))
        c.create_text(88, 47, anchor="w", text=name, fill=theme.TEXT,
                      font=("Segoe UI", 15, "bold"))
        c.create_text(89, 73, anchor="w", text=kind, fill=theme.DIM, font=(theme.MONO, 10))

    def _show_card(self):
        self._draw_card()
        self.status.configure(text=f"Card {self.index + 1} of {len(self.cards)}")
        self.timer = self.window.after(self.card_ms, self._advance)

    def _advance(self):
        self.timer = None
        if self.index + 1 == len(self.cards):
            self.stop("Demo complete")
            return
        self.index += 1
        self.canvas.delete("all")
        self.timer = self.window.after(self.gap_ms, self._show_card)

    def start(self):
        if self.timer is not None:
            return
        self.index = 0
        self.toggle.configure(text="Stop", command=self.stop)
        self._show_card()

    def stop(self, message="Stopped"):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self._draw_card()
        self.status.configure(text=message)
        self.toggle.configure(text="Replay", command=self.start)

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.window.destroy()

    def show(self):
        self.window.deiconify()
        self.window.lift()
