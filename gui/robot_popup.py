"""Animated, non-modal reminder that slides in above the lower-left taskbar."""

import tkinter as tk
from tkinter import ttk


_COLORS = {
    "habit": ("#e5f3e8", "#3f765a", "HABIT CHECK-IN"),
    "achievement": ("#e5f3e8", "#3f765a", "NICE WORK!"),
    "sleep": ("#eae5f5", "#746293", "SLEEP WIND-DOWN"),
    "limit": ("#fae9df", "#a36145", "SCREEN-TIME NUDGE"),
    "prediction": ("#f8efda", "#947239", "A LITTLE HEADS-UP"),
    "break": ("#e1eff4", "#4d7888", "BREAK TIME"),
}


class RobotPopup:
    """A small animated Tk window with dismiss and snooze actions."""

    def __init__(self, parent, reminder, on_close, on_snooze):
        self.parent = parent
        self.reminder = reminder
        self.on_close = on_close
        self.on_snooze = on_snooze
        self.window = tk.Toplevel(parent)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg="#92a99b")
        self.window.geometry("390x170")
        self._closed = False
        self._animation_step = 0
        self._after_ids = set()

        background, accent, title = _COLORS.get(
            reminder["kind"], ("#e8f4ee", "#4a7665", "A-CAVE CHECK-IN"),
        )
        card = tk.Frame(
            self.window, bg=background, highlightbackground="#92a99b",
            highlightthickness=2,
        )
        card.pack(fill="both", expand=True, padx=2, pady=2)
        self.robot_canvas = tk.Canvas(
            card, width=92, height=126, bg=background, highlightthickness=0,
        )
        self.robot_canvas.pack(side="left", padx=(8, 2), pady=8)
        self._draw_robot()

        content = tk.Frame(card, bg=background)
        content.pack(side="left", fill="both", expand=True, padx=(4, 10), pady=10)
        ttk.Label(
            content, text=title, background=background, foreground=accent,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        tk.Label(
            content, text=reminder["message"], bg=background, fg="#34483f",
            justify="left", anchor="nw", wraplength=258,
            font=("Segoe UI", 10),
        ).pack(anchor="w", fill="both", expand=True, pady=(5, 2))
        buttons = tk.Frame(content, bg=background)
        buttons.pack(anchor="e", pady=(3, 0))
        tk.Button(
            buttons, text="Snooze 10 min", command=self._snooze,
            bg="#f5f2eb", fg="#34483f", relief="flat", padx=8, pady=3,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            buttons, text="Got it", command=self.dismiss,
            bg=accent, fg="white", activebackground=accent, relief="flat",
            padx=12, pady=3,
        ).pack(side="left")

        self.window.bind("<Escape>", lambda _event: self.dismiss())
        self.window.protocol("WM_DELETE_WINDOW", self.dismiss)
        self._slide_in()
        self._animate()
        self._schedule(20000, self.dismiss)

    def _draw_robot(self):
        canvas = self.robot_canvas
        canvas.create_line(46, 15, 46, 23, fill="#7b9f91", width=3, tags="bot")
        canvas.create_oval(42, 8, 50, 16, fill="#f3bd72", outline="", tags="bot")
        canvas.create_oval(
            18, 24, 74, 72, fill="#d9ede3", outline="#769c8d", width=2,
            tags="bot",
        )
        canvas.create_rectangle(
            24, 35, 68, 59, fill="#fffdf8", outline="#9cb8aa", tags="bot",
        )
        self.left_eye = canvas.create_oval(
            34, 41, 40, 48, fill="#4a7665", outline="", tags="bot",
        )
        self.right_eye = canvas.create_oval(
            52, 41, 58, 48, fill="#4a7665", outline="", tags="bot",
        )
        canvas.create_arc(
            39, 45, 54, 57, start=205, extent=130, style="arc",
            outline="#d28f74", width=2, tags="bot",
        )
        canvas.create_oval(7, 37, 18, 57, fill="#d9ede3", outline="#769c8d", tags="bot")
        self.arm = canvas.create_line(
            74, 47, 84, 40, fill="#769c8d", width=4, capstyle="round", tags="bot",
        )
        canvas.create_oval(80, 34, 88, 42, fill="#f3bd72", outline="", tags="bot")
        canvas.create_oval(35, 73, 57, 91, fill="#e9ddf1", outline="#9982aa", width=2, tags="bot")
        canvas.create_oval(43, 78, 49, 84, fill="#f3bd72", outline="", tags="bot")

    def _slide_in(self):
        width, height = 390, 170
        y = self.parent.winfo_screenheight() - height - 48
        self._target_x = 18
        self._target_y = max(8, y)
        self._slide_x = -width
        self.window.geometry(f"{width}x{height}+{self._slide_x}+{self._target_y}")
        self._slide()

    def _slide(self):
        if self._closed:
            return
        distance = self._target_x - self._slide_x
        if distance <= 8:
            self._slide_x = self._target_x
        else:
            self._slide_x += max(8, int(distance * 0.28))
        self.window.geometry(f"+{self._slide_x}+{self._target_y}")
        if self._slide_x < self._target_x:
            self._schedule(16, self._slide)

    def _animate(self):
        if self._closed:
            return
        self._animation_step += 1
        offset = 2 if self._animation_step % 2 else -2
        self.robot_canvas.move("bot", 0, offset)
        if self._animation_step % 20 == 0:
            self.robot_canvas.coords(self.left_eye, 34, 44, 40, 45)
            self.robot_canvas.coords(self.right_eye, 52, 44, 58, 45)
            self._schedule(120, self._open_eyes)
        wave = self._animation_step % 12
        elbow_y = 38 if wave < 6 else 45
        self.robot_canvas.coords(self.arm, 74, 47, 82, elbow_y)
        self._schedule(180, self._animate)

    def _open_eyes(self):
        if not self._closed:
            self.robot_canvas.coords(self.left_eye, 34, 41, 40, 48)
            self.robot_canvas.coords(self.right_eye, 52, 41, 58, 48)

    def _snooze(self):
        self.on_snooze(self.reminder)
        self.dismiss()

    def dismiss(self):
        if self._closed:
            return
        self._closed = True
        for after_id in tuple(self._after_ids):
            try:
                self.window.after_cancel(after_id)
            except tk.TclError:
                pass
        self._after_ids.clear()
        self._slide_out(12)

    def _slide_out(self, remaining):
        if remaining <= 0:
            try:
                self.window.destroy()
            except tk.TclError:
                return
            self.on_close()
            return
        try:
            self.window.geometry(f"+{self._slide_x - 34}+{self._target_y}")
            self._slide_x -= 34
            after_id = self.window.after(16, lambda: self._slide_out(remaining - 1))
            self._after_ids.add(after_id)
        except tk.TclError:
            self.on_close()

    def _schedule(self, delay, callback):
        after_id = self.window.after(delay, callback)
        self._after_ids.add(after_id)
