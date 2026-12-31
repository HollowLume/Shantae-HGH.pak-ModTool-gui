#!/usr/bin/env python3
"""GUI for Shantae: HGH sprite sheets. Keep next to hgh_anb.py and hgh_pak.py."""
import os, queue, tempfile, threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import hgh_anb, hgh_pak

def anb_names(path):
    if not path.lower().endswith(".pak"): return [os.path.basename(path)]
    with open(path, "rb") as f:
        return [e["name"] for e in hgh_pak.parse(f.read())[2] if e["name"].lower().endswith(".anb")]

def run(source, name, sheet, out, progress):
    """Export if out is None, else import. Handles .pak and .anb sources."""
    with tempfile.TemporaryDirectory() as tmp:
        anb = source
        if source.lower().endswith(".pak"):
            hgh_pak.unpack(source, tmp)
            anb = hgh_pak.local_path(tmp, name)
        if out is None: return hgh_anb.export(anb, sheet, progress)
        if anb == source: return hgh_anb.importer(anb, sheet, out, progress)
        msg = hgh_anb.importer(anb, sheet, anb, progress)
        hgh_pak.pack(source, tmp, out)
        return msg.rsplit("saved", 1)[0] + "saved " + out

class App:
    def __init__(self, root):
        self.root, self.q, self.source = root, queue.Queue(), ""
        root.title("Shantae HGH Sprite Sheets"); root.minsize(480, 0)
        f = ttk.Frame(root, padding=12); f.pack(fill="both", expand=True)
        f.columnconfigure(0, weight=1)
        self.label = ttk.Label(f, text="No file opened")
        self.label.grid(row=0, column=0, sticky="w")
        self.open_btn = ttk.Button(f, text="Open .pak / .anb", command=self.open)
        self.open_btn.grid(row=0, column=1, sticky="e")
        self.pick = ttk.Combobox(f, state="readonly")
        self.pick.grid(row=1, column=0, columnspan=2, sticky="ew", pady=8)
        self.exp = ttk.Button(f, text="Export sprite sheet…", command=self.export, state="disabled")
        self.imp = ttk.Button(f, text="Import edited sheet…", command=self.load, state="disabled")
        self.exp.grid(row=2, column=0, sticky="w"); self.imp.grid(row=2, column=1, sticky="e")
        self.bar = ttk.Progressbar(f); self.bar.grid(row=3, column=0, columnspan=2, sticky="ew", pady=8)
        self.status = ttk.Label(f, wraplength=450); self.status.grid(row=4, column=0, columnspan=2, sticky="w")

    def open(self):
        p = filedialog.askopenfilename(filetypes=[("Game files", "*.pak *.anb"), ("All files", "*")])
        if not p: return
        try: names = anb_names(p)
        except BaseException as e: return messagebox.showerror("Can't open", str(e))
        if not names: return messagebox.showerror("Can't open", "No .anb files inside")
        self.source = p
        self.label["text"] = os.path.basename(p)
        self.pick["values"] = names; self.pick.current(len(names) - 1)
        self.exp["state"] = self.imp["state"] = "normal"

    def export(self):
        stem = os.path.splitext(self.pick.get().replace(":", "_"))[0]
        sheet = filedialog.asksaveasfilename(defaultextension=".png", initialfile=stem + "_sheet.png",
                                             filetypes=[("PNG", "*.png")])
        if sheet: self.start(sheet, None)

    def load(self):
        sheet = filedialog.askopenfilename(title="Edited sheet", filetypes=[("PNG", "*.png")])
        if not sheet: return
        ext = os.path.splitext(self.source)[1]
        out = filedialog.asksaveasfilename(title="Save new game file", defaultextension=ext,
                                           filetypes=[("Game file", "*" + ext)])
        if not out: return
        if os.path.abspath(out) == os.path.abspath(self.source):
            return messagebox.showerror("Pick a new name", "Don't overwrite the original.")
        self.start(sheet, out)

    def start(self, sheet, out):
        for w in (self.open_btn, self.exp, self.imp): w["state"] = "disabled"
        self.status["text"] = "Working…"
        args = (self.source, self.pick.get(), sheet, out)
        def work():
            try: self.q.put(("done", run(*args, lambda i, n: self.q.put(("bar", i * 100 / n)))))
            except BaseException as e: self.q.put(("error", str(e) or repr(e)))
        threading.Thread(target=work, daemon=True).start()
        self.poll()

    def poll(self):
        while not self.q.empty():
            kind, value = self.q.get()
            if kind == "bar": self.bar["value"] = value; continue
            for w in (self.open_btn, self.exp, self.imp): w["state"] = "normal"
            self.status["text"] = value
            if kind == "error": messagebox.showerror("Failed", value)
            return
        self.root.after(100, self.poll)

if __name__ == "__main__":
    root = tk.Tk(); App(root); root.mainloop()
