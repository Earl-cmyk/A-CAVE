"""Robot illustration and calm, data-based check-in display."""

import tkinter as tk


class RobotCompanion(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg="#fbf8f1")
        self.canvas = tk.Canvas(self, width=160, height=150, bg="#fbf8f1", highlightthickness=0)
        self.canvas.pack(side="left", padx=(0, 14))
        self._draw_robot()
        self.dialogue = tk.Text(
            self, height=6, wrap="word", state="disabled", bg="#e8f4ee",
            fg="#33453d", relief="flat", padx=12, pady=10, font=("Segoe UI", 10),
        )
        self.dialogue.pack(side="left", fill="both", expand=True)

    def _draw_robot(self):
        canvas = self.canvas
        canvas.create_line(80, 14, 80, 25, fill="#7b9f91", width=4)
        canvas.create_oval(74, 7, 86, 19, fill="#f3bd72", outline="")
        canvas.create_rectangle(37, 29, 123, 94, fill="#d9ede3", outline="#769c8d", width=3)
        canvas.create_rectangle(47, 43, 113, 78, fill="#fffdf8", outline="#9cb8aa", width=2)
        canvas.create_oval(61, 54, 71, 65, fill="#4a7665", outline="")
        canvas.create_oval(89, 54, 99, 65, fill="#4a7665", outline="")
        canvas.create_arc(68, 61, 92, 75, start=200, extent=140, style="arc", outline="#d28f74", width=2)
        canvas.create_rectangle(23, 45, 37, 78, fill="#d9ede3", outline="#769c8d", width=3)
        canvas.create_rectangle(123, 45, 137, 78, fill="#d9ede3", outline="#769c8d", width=3)
        canvas.create_rectangle(52, 94, 108, 128, fill="#e9ddf1", outline="#9982aa", width=3)
        canvas.create_rectangle(42, 127, 61, 138, fill="#d9ede3", outline="#769c8d", width=2)
        canvas.create_rectangle(99, 127, 118, 138, fill="#d9ede3", outline="#769c8d", width=2)
        canvas.create_oval(74, 103, 86, 115, fill="#f3bd72", outline="")

    def set_messages(self, messages):
        self.dialogue.configure(state="normal")
        self.dialogue.delete("1.0", "end")
        self.dialogue.insert("1.0", "\n\n".join(messages))
        self.dialogue.configure(state="disabled")
