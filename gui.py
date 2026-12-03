"""WinDoctor desktop interface."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading
import queue
import webbrowser
import json
from windoctor import collect, render_report
from history import save_snapshot, compare
from repairs import flush_dns

def main():
    root = tk.Tk()
    root.title("WinDoctor")
    root.geometry("620x400")
    root.minsize(480, 320)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="WinDoctor", font=("Segoe UI", 26, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Read-only diagnostics • Local reports").pack(anchor="w", pady=(0, 20))
    status = tk.StringVar(value="Ready")
    results = queue.Queue()
    buttons = []
    def busy(task):
        for b in buttons:
            b.configure(state="disabled")
        status.set("Working…")
        def worker():
            try:
                results.put((True, task()))
            except Exception as exc:
                results.put((False, str(exc)))
        threading.Thread(target=worker, daemon=True).start()
    def poll():
        try:
            ok, value = results.get_nowait()
            status.set("Completed" if ok else "Failed")
            for b in buttons:
                b.configure(state="normal")
            if ok and isinstance(value, Path):
                webbrowser.open(value.resolve().as_uri())
            elif ok:
                messagebox.showinfo("WinDoctor", str(value))
            else:
                messagebox.showerror("WinDoctor", value)
        except queue.Empty:
            pass
        root.after(150, poll)
    def scan():
        target = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML report", "*.html")])
        if not target:
            return
        def task():
            data = collect()
            path = Path(target)
            path.write_text(render_report(data), encoding="utf-8")
            save_snapshot(data, path.parent / "windoctor-history")
            return path
        busy(task)
    def comparison():
        paths = filedialog.askopenfilenames(filetypes=[("JSON snapshots", "*.json")])
        if len(paths) != 2:
            messagebox.showinfo("Compare", "Select exactly two snapshots, oldest first.")
            return
        target = filedialog.asksaveasfilename(defaultextension=".json")
        if target:
            def task():
                old, new = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
                Path(target).write_text(json.dumps(compare(old, new), indent=2), encoding="utf-8")
                return "Comparison saved."
            busy(task)
    def repair():
        if messagebox.askyesno("Confirm DNS cache flush", "Clear the local DNS resolver cache? Administrator privileges may be required."):
            busy(flush_dns)
    for label, command in [("Run diagnostic and open report", scan), ("Compare two saved snapshots", comparison), ("Repair: flush DNS cache", repair)]:
        button = ttk.Button(frame, text=label, command=command)
        button.pack(fill="x", pady=6)
        buttons.append(button)
    ttk.Label(frame, textvariable=status).pack(anchor="w", pady=20)
    root.after(150, poll)
    root.mainloop()

if __name__ == "__main__":
    main()
