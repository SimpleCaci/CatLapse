import ctypes
import ctypes.wintypes as wt
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk

APP_NAME = "CatLapse"
ROOT = Path(__file__).resolve().parent
SESSIONS = ROOT / "sessions"
SESSIONS.mkdir(exist_ok=True)
CONFIG = ROOT / "catlapse.json"
BG = "#2a2726"
PANEL = "#373230"
CREAM = "#fff3df"
MUTED = "#c9bda9"
BLUE = "#5f8fbd"
BLUE_ACTIVE = "#79a9d8"
YELLOW = "#f2c55c"
TEAL = "#45c4bf"
RED = "#f18a80"
MUTEX_NAME = "Local\\CatLapse-SingleInstance"

user32 = ctypes.windll.user32
user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM), wt.LPARAM]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
kernel32 = ctypes.windll.kernel32
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetLastError.restype = wt.DWORD
kernel32.ReleaseMutex.argtypes = [wt.HANDLE]
kernel32.CloseHandle.argtypes = [wt.HANDLE]

class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def windows():
    found = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value.strip()
            if title:
                found.append((title, int(hwnd)))
        return True
    user32.EnumWindows(cb, 0)
    return found


def monitors():
    result = []
    MONITORENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
    @MONITORENUMPROC
    def cb(hmon, _hdc, _rect, _data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(info))
        r = info.rcMonitor
        result.append((len(result) + 1, r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1
    user32.EnumDisplayMonitors(0, 0, cb, 0)
    return result


def ffmpeg_candidates():
    candidates = []
    for name in ("ffmpeg.exe", "ffmpeg"):
        p = shutil.which(name)
        if p:
            candidates.append(Path(p))
    profiles = [Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("USERPROFILE", str(Path.home()))) / "AppData" / "Local"]
    profiles = list(dict.fromkeys(p for p in profiles if str(p)))
    for local in profiles:
        candidates += [local / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
                       local / "Microsoft" / "WinGet" / "Packages" / "Gyan.FFmpeg.Shared_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-9.1-full_build-shared" / "bin" / "ffmpeg.exe",
                       local / "Microsoft" / "WinGet" / "Packages" / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-9.1-full_build" / "bin" / "ffmpeg.exe"]
    candidates += [
                   Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "ffmpeg" / "bin" / "ffmpeg.exe",
                   Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "FFmpeg" / "bin" / "ffmpeg.exe"]
    roots = [local / "Microsoft" / "WinGet" / "Packages" for local in profiles] + [
             Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "WinGet" / "Packages"]
    for root in roots:
        if root.exists():
            try:
                candidates.extend(root.glob("**/ffmpeg.exe"))
            except OSError:
                pass
    seen = set()
    for p in candidates:
        try:
            p = p.resolve()
        except OSError:
            continue
        if p.exists() and str(p).lower() not in seen:
            seen.add(str(p).lower())
            yield p


def human_time(seconds):
    return str(dt.timedelta(seconds=int(seconds)))


def acquire_instance_mutex():
    handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if not handle or kernel32.GetLastError() == 183:
        if handle: kernel32.CloseHandle(handle)
        return None
    return handle


def release_instance_mutex(handle):
    if handle:
        kernel32.ReleaseMutex(handle)
        kernel32.CloseHandle(handle)


class CatLapse(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("980x700")
        self.minsize(900, 620)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.source_kind = tk.StringVar(value="")
        self.source_value = tk.StringVar(value="")
        self.interval = tk.StringVar(value="10")
        self.custom_interval = tk.StringVar(value="10")
        self.fps = tk.StringVar(value="24")
        self.status = tk.StringVar(value="Choose a window or monitor to begin.")
        self.source_status = tk.StringVar(value="No source selected")
        self.elapsed = tk.StringVar(value="00:00:00")
        self.frames = tk.StringVar(value="0")
        self.last_save = tk.StringVar(value="—")
        self.folder = tk.StringVar(value="—")
        self.session = None
        self.running = False
        self.paused = False
        self.stop_event = threading.Event()
        self.worker = None
        self.focus_card = None
        self.focus_task = ""
        self.focus_subnote = ""
        self.focus_task_box = None
        self.focus_subnote_box = None
        self.focus_task_font = None
        self.focus_subnote_font = None
        self.focus_timer = tk.StringVar(value="00:00:00")
        self.focus_timer_running = False
        self.focus_timer_started = 0.0
        self.focus_timer_total = 0.0
        self.focus_timer_button = None
        self.ffmpeg = next(ffmpeg_candidates(), None)
        self.build_style()
        self.build_ui()
        self.refresh_sources()
        self.refresh_sessions()
        self.after(250, self.tick)

    def build_style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=CREAM, font=("Segoe UI", 10))
        s.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
        s.configure("Panel.TLabel", background=PANEL, foreground=CREAM, font=("Segoe UI", 10))
        s.configure("Title.TLabel", background=BG, foreground=CREAM, font=("Segoe UI", 22, "bold"))
        s.configure("Section.TLabel", background=BG, foreground=BLUE_ACTIVE, font=("Segoe UI", 11, "bold"))
        s.configure("TButton", background="#504943", foreground=CREAM, padding=(12, 7), borderwidth=0)
        s.map("TButton", background=[("active", BLUE_ACTIVE)])
        s.configure("Accent.TButton", background=BLUE, foreground=CREAM, font=("Segoe UI", 10, "bold"))
        s.configure("TCombobox", fieldbackground="#4b4541", background="#4b4541", foreground=CREAM)
        s.configure("Treeview", background="#302c2a", fieldbackground="#302c2a", foreground=CREAM, rowheight=25)
        s.configure("Treeview.Heading", background="#514943", foreground=CREAM)

    def build_ui(self):
        top = ttk.Frame(self); top.pack(fill="x", padx=24, pady=(20, 8))
        ttk.Label(top, text="CatLapse", style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="study timelapses, one frame at a time", style="Muted.TLabel").pack(side="left", padx=14, pady=(9, 0))
        ttk.Button(top, text="Current Task", command=self.open_focus_card).pack(side="right", padx=4)
        ttk.Button(top, text="Open Save Folder", command=self.open_save_folder).pack(side="right", padx=4)
        ttk.Button(top, text="Refresh", command=self.refresh_all).pack(side="right")

        main = ttk.Frame(self); main.pack(fill="both", expand=True, padx=24, pady=8)
        left = ttk.Frame(main, style="Panel.TFrame", padding=16); left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        right = ttk.Frame(main, style="Panel.TFrame", padding=16); right.pack(side="right", fill="y", ipadx=8)
        self.build_capture_panel(left)
        self.build_status_panel(right)

        bottom = ttk.Frame(self); bottom.pack(fill="x", padx=24, pady=(0, 18))
        ttk.Label(bottom, textvariable=self.status, style="Muted.TLabel").pack(side="left")
        ttk.Button(bottom, text="Export MP4", command=self.export_mp4).pack(side="right", padx=4)

    def build_capture_panel(self, p):
        ttk.Label(p, text="1  Capture source", style="Section.TLabel").pack(anchor="w")
        ttk.Label(p, text="Pick one visible window or a monitor. Nothing is selected by default.", style="Panel.TLabel").pack(anchor="w", pady=(3, 10))
        ttk.Label(p, text="Open windows", style="Panel.TLabel").pack(anchor="w")
        self.windows_box = ttk.Combobox(p, textvariable=self.source_value, state="readonly", width=62)
        self.windows_box.pack(fill="x", pady=(3, 8)); self.windows_box.bind("<<ComboboxSelected>>", lambda _e: self.select_window())
        ttk.Label(p, text="Monitors", style="Panel.TLabel").pack(anchor="w")
        self.monitors_box = ttk.Combobox(p, state="readonly", width=62)
        self.monitors_box.pack(fill="x", pady=(3, 8)); self.monitors_box.bind("<<ComboboxSelected>>", lambda _e: self.select_monitor())
        ttk.Label(p, textvariable=self.source_status, style="Muted.TLabel").pack(anchor="w", pady=(0, 10))
        preview = tk.Frame(p, bg="#191716", height=210, highlightbackground="#63584f", highlightthickness=1)
        preview.pack(fill="x", pady=(0, 16)); preview.pack_propagate(False)
        self.preview = preview
        self.preview_label = ttk.Label(preview, text="Preview appears here after a source is selected", style="Panel.TLabel")
        self.preview_label.place(relx=.5, rely=.5, anchor="center")
        ttk.Label(p, text="2  Timing", style="Section.TLabel").pack(anchor="w")
        timing = ttk.Frame(p, style="Panel.TFrame"); timing.pack(fill="x", pady=(7, 6))
        ttk.Label(timing, text="Capture interval", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        self.interval_box = ttk.Combobox(timing, textvariable=self.interval, values=["1", "2", "5", "10", "30", "60", "Custom"], state="readonly", width=12)
        self.interval_box.grid(row=0, column=1, padx=10); self.interval_box.bind("<<ComboboxSelected>>", lambda _e: self.update_estimate())
        ttk.Label(timing, text="seconds / frame", style="Panel.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Label(timing, text="Playback frame rate", style="Panel.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Combobox(timing, textvariable=self.fps, values=["24", "30"], state="readonly", width=12).grid(row=1, column=1, padx=10, pady=(8, 0))
        ttk.Label(timing, text="fps", style="Panel.TLabel").grid(row=1, column=2, sticky="w", pady=(8, 0))
        estimate_row = ttk.Frame(p, style="Panel.TFrame"); estimate_row.pack(fill="x", pady=(10, 0))
        ttk.Label(estimate_row, text="Estimated video length for 1 hour: ", style="Muted.TLabel").pack(side="left")
        self.estimate = ttk.Label(estimate_row, text="00:02:30", style="Muted.TLabel"); self.estimate.pack(side="left", padx=(4, 0))
        actions = ttk.Frame(p, style="Panel.TFrame"); actions.pack(fill="x", pady=(16, 0))
        self.start_btn = ttk.Button(actions, text="Start", style="Accent.TButton", command=self.start); self.start_btn.pack(side="left")
        self.pause_btn = ttk.Button(actions, text="Pause", command=self.pause_resume, state="disabled"); self.pause_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(actions, text="Stop", command=self.stop, state="disabled"); self.stop_btn.pack(side="left")

    def build_status_panel(self, p):
        ttk.Label(p, text="Live status", style="Section.TLabel").pack(anchor="w")
        for label, var in (("Source", self.source_status), ("Elapsed", self.elapsed), ("Frames saved", self.frames), ("Last successful save", self.last_save), ("Session folder", self.folder)):
            ttk.Label(p, text=label, style="Panel.TLabel").pack(anchor="w", pady=(14, 0))
            ttk.Label(p, textvariable=var, style="Muted.TLabel", wraplength=230).pack(anchor="w")
        ttk.Separator(p).pack(fill="x", pady=18)
        ttk.Label(p, text="Previous sessions", style="Section.TLabel").pack(anchor="w")
        self.sessions_box = ttk.Combobox(p, state="readonly", width=30)
        self.sessions_box.pack(fill="x", pady=(7, 4)); self.sessions_box.bind("<<ComboboxSelected>>", lambda _e: self.load_session())
        ttk.Label(p, text="Select a session to open or export its existing JPG frames.", style="Muted.TLabel", wraplength=230).pack(anchor="w")

    def refresh_sources(self):
        self.win_items = windows()
        self.windows_box["values"] = [f"{t}" for t, _ in self.win_items]
        mons = monitors(); self.mon_items = mons
        self.monitors_box["values"] = [f"Monitor {i}: {w} × {h}  ({x}, {y})" for i, x, y, w, h in mons]
        if not self.source_kind.get():
            self.source_status.set("No source selected")
        self.status.set(f"Found {len(self.win_items)} visible windows and {len(mons)} monitor(s).")

    def refresh_all(self):
        self.refresh_sources(); self.refresh_sessions(); self.preview_source()

    def select_window(self):
        i = self.windows_box.current()
        if i >= 0:
            self.source_kind.set("window"); self.source_value.set(self.win_items[i][0]); self.source_hwnd = self.win_items[i][1]
            self.source_status.set(self.win_items[i][0]); self.preview_source()

    def select_monitor(self):
        i = self.monitors_box.current()
        if i >= 0:
            self.source_kind.set("monitor"); self.source_monitor = self.mon_items[i]; self.source_value.set(f"Monitor {self.source_monitor[0]}")
            self.source_status.set(self.monitors_box.get()); self.preview_source()

    def preview_source(self):
        if not self.source_kind.get(): return
        self.status.set("Capturing a preview…")
        threading.Thread(target=self.capture_preview, daemon=True).start()

    def capture_preview(self):
        if not self.ffmpeg:
            self.after(0, lambda: (self.show_preview_message("Preview needs FFmpeg\nInstall FFmpeg, then click Refresh."), self.status.set("Preview unavailable: FFmpeg was not found. Capture is still configured safely."))); return
        path = ROOT / "preview.jpg"
        ok, msg = self.capture_frame(path)
        if ok:
            try:
                image = Image.open(path).convert("RGB")
                image.thumbnail((620, 190))
                photo = ImageTk.PhotoImage(image)
                self.after(0, lambda p=photo: self.show_preview(p))
            except Exception:
                pass
        self.after(0, lambda: (self.show_preview_message(msg) if not ok else None, self.status.set("Preview ready." if ok else msg)))

    def show_preview(self, photo):
        self.preview_photo = photo
        self.preview_label.configure(image=photo, text="")

    def show_preview_message(self, message):
        self.preview_label.configure(image="", text=message)

    def capture_frame(self, path):
        if self.source_kind.get() == "window":
            if not user32.IsWindow(self.source_hwnd) or user32.IsIconic(self.source_hwnd):
                return False, "The selected window is closed or minimized; capture paused safely."
            source = f"title={self.source_value.get()}"
            cmd = [str(self.ffmpeg), "-y", "-f", "gdigrab", "-framerate", "1", "-i", source, "-frames:v", "1", "-q:v", "3", str(path)]
        elif self.source_kind.get() == "monitor":
            _, x, y, w, h = self.source_monitor
            cmd = [str(self.ffmpeg), "-y", "-f", "gdigrab", "-framerate", "1", "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}", "-i", "desktop", "-frames:v", "1", "-q:v", "3", str(path)]
        else:
            return False, "Choose a window or monitor first."
        try:
            p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW, text=True)
            if p.returncode == 0 and path.exists() and path.stat().st_size > 0: return True, ""
            return False, "FFmpeg could not capture this source. It may be protected or unavailable."
        except Exception as e:
            return False, f"Capture failed: {e}"

    def current_interval(self):
        try:
            return float(self.custom_interval.get() if self.interval.get() == "Custom" else self.interval.get())
        except ValueError: return 10.0

    def update_estimate(self):
        self.estimate.config(text=human_time(3600 / self.current_interval() / float(self.fps.get())))

    def new_session(self):
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = SESSIONS / stamp; path.mkdir(parents=True, exist_ok=False)
        meta = {"source": self.source_value.get(), "kind": self.source_kind.get(), "interval": self.current_interval(), "fps": int(self.fps.get()), "created": stamp}
        (path / "session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return path

    def start(self):
        if not self.source_kind.get():
            messagebox.showwarning(APP_NAME, "Choose an open window or a monitor first. CatLapse will never fall back to the whole desktop."); return
        if not self.ffmpeg:
            messagebox.showerror(APP_NAME, "FFmpeg was not found. Install it with WinGet, then click Refresh. CatLapse did not change PATH or reinstall anything."); return
        try: self.session = self.new_session()
        except OSError as e: messagebox.showerror(APP_NAME, f"Could not create the session folder:\n{e}"); return
        self.running = True; self.paused = False; self.stop_event.clear(); self.frames.set("0"); self.elapsed.set("00:00:00"); self.last_save.set("—"); self.folder.set(str(self.session))
        self.start_btn.config(state="disabled"); self.pause_btn.config(state="normal"); self.stop_btn.config(state="normal"); self.status.set("Recording…")
        self.worker = threading.Thread(target=self.record_loop, daemon=True); self.worker.start()

    def record_loop(self):
        started = time.time(); index = 1
        while not self.stop_event.is_set():
            if self.paused: time.sleep(.2); continue
            target = self.session / f"frame_{index:06d}.jpg"; temp = self.session / f".frame_{index:06d}.tmp.jpg"
            if shutil.disk_usage(self.session).free < 50 * 1024 * 1024:
                self.after(0, lambda: self.status.set("Capture paused: less than 50 MB free. Free space and Resume.")); self.paused = True; continue
            ok, msg = self.capture_frame(temp)
            if not ok:
                self.paused = True; self.after(0, lambda m=msg: self.status.set(m)); continue
            try: temp.replace(target)
            except OSError as e:
                self.paused = True; self.after(0, lambda e=e: self.status.set(f"Save failed; capture paused: {e}")); continue
            index += 1; self.after(0, lambda n=index - 1, t=started: (self.frames.set(str(n)), self.last_save.set(dt.datetime.now().strftime("%H:%M:%S")), self.elapsed.set(human_time(time.time() - t))))
            self.stop_event.wait(self.current_interval())

    def pause_resume(self):
        self.paused = not self.paused; self.pause_btn.config(text="Resume" if self.paused else "Pause"); self.status.set("Paused safely." if self.paused else "Recording…")

    def stop(self):
        self.stop_event.set(); self.running = False; self.paused = False; self.start_btn.config(state="normal"); self.pause_btn.config(state="disabled", text="Pause"); self.stop_btn.config(state="disabled"); self.status.set("Capture stopped. Raw JPG frames are kept."); self.refresh_sessions()

    def refresh_sessions(self):
        items = sorted([p for p in SESSIONS.iterdir() if p.is_dir()], reverse=True)
        self.session_paths = items; self.sessions_box["values"] = [p.name for p in items]

    def load_session(self):
        i = self.sessions_box.current()
        if i >= 0:
            self.session = self.session_paths[i]; self.folder.set(str(self.session)); self.status.set(f"Loaded {self.session.name}; existing frames are ready to export.")

    def open_save_folder(self):
        target = self.session if self.session and self.session.exists() else SESSIONS
        os.startfile(str(target))

    def export_mp4(self):
        if not self.session or not self.session.exists():
            messagebox.showinfo(APP_NAME, "Select a previous session or record one first."); return
        frames = sorted(self.session.glob("frame_*.jpg"))
        if not frames: messagebox.showinfo(APP_NAME, "This session has no completed JPG frames yet."); return
        if not self.ffmpeg: messagebox.showerror(APP_NAME, "FFmpeg was not found. Capture remains usable; install FFmpeg and retry Export MP4."); return
        out = self.session / "timelapse.mp4"
        cmd = [str(self.ffmpeg), "-y", "-framerate", str(self.session_fps()), "-i", str(self.session / "frame_%06d.jpg"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
        self.status.set("Exporting MP4…")
        def work():
            p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300, creationflags=subprocess.CREATE_NO_WINDOW, text=True)
            self.after(0, lambda: self.status.set(f"MP4 ready: {out.name}" if p.returncode == 0 else "Export failed; raw JPG frames remain. Retry Export MP4 after fixing FFmpeg."))
        threading.Thread(target=work, daemon=True).start()

    def session_fps(self):
        try: return json.loads((self.session / "session.json").read_text(encoding="utf-8")).get("fps", int(self.fps.get()))
        except Exception: return int(self.fps.get())

    def open_focus_card(self):
        if self.focus_card and self.focus_card.winfo_exists():
            self.focus_card.deiconify(); self.focus_card.lift(); return
        self.focus_card = tk.Toplevel(self)
        self.focus_card.title("CatLapse — Current Task")
        self.focus_card.geometry("1100x700")
        self.focus_card.minsize(620, 420)
        self.focus_card.configure(bg="#18232d")
        self.focus_card.protocol("WM_DELETE_WINDOW", self.close_focus_card)
        self.focus_card.bind("<Configure>", lambda _e: self.fit_focus_text())
        saved = self.load_focus_notes()
        self.focus_task = saved.get("task", "")
        self.focus_subnote = saved.get("subnote", "")
        header = tk.Frame(self.focus_card, bg="#18232d")
        header.pack(fill="x", padx=52, pady=(34, 0))
        tk.Label(header, text="CURRENT TASK", bg="#18232d", fg=YELLOW, font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Label(header, text="FOCUS MODE", bg="#18232d", fg="#8ea2b3", font=("Segoe UI", 9, "bold")).pack(side="right")
        tk.Frame(self.focus_card, bg=BLUE, height=2).pack(fill="x", padx=52, pady=(10, 0))
        body = tk.Frame(self.focus_card, bg="#18232d")
        body.pack(fill="both", expand=True, padx=52, pady=(4, 18))
        self.focus_task_font = tkfont.Font(family="Segoe UI", size=58, weight="bold")
        self.focus_task_box = tk.Text(body, bg="#18232d", fg="#f3f7fb", insertbackground=YELLOW, relief="flat", wrap="word", bd=0, height=4, font=self.focus_task_font, padx=10, pady=20, undo=True)
        self.focus_task_box.pack(fill="both", expand=True)
        self.focus_task_box.insert("1.0", self.focus_task)
        self.focus_task_box.tag_configure("center", justify="center")
        self.focus_task_box.tag_add("center", "1.0", "end")
        self.focus_task_box.bind("<KeyRelease>", lambda _e: self.focus_changed())
        self.focus_subnote_font = tkfont.Font(family="Segoe UI", size=19)
        note_frame = tk.Frame(body, bg="#243544", padx=18, pady=10)
        note_frame.pack(fill="x", pady=(8, 0))
        tk.Label(note_frame, text="SUBNOTE", bg="#243544", fg="#8ea2b3", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.focus_subnote_box = tk.Text(note_frame, bg="#243544", fg="#d8e4ee", insertbackground=YELLOW, relief="flat", wrap="word", bd=0, height=1, font=self.focus_subnote_font, padx=0, pady=4, undo=True)
        self.focus_subnote_box.pack(fill="x")
        self.focus_subnote_box.insert("1.0", self.focus_subnote)
        self.focus_subnote_box.bind("<KeyRelease>", lambda _e: (self.resize_subnote(), self.focus_changed()))
        self.resize_subnote()
        footer = tk.Frame(self.focus_card, bg="#18232d")
        footer.pack(fill="x", padx=52, pady=(0, 28))
        tk.Label(footer, text="Click the text to edit · autosaves in the background", bg="#18232d", fg="#718697", font=("Segoe UI", 9)).pack(side="left")
        tk.Button(footer, text="Next Task", command=self.next_focus_task, bg="#2c3a47", fg="#d8e4ee", activebackground=BLUE, activeforeground="white", relief="flat", bd=0, padx=12, pady=6).pack(side="right", padx=(8, 0))
        self.focus_timer_button = tk.Button(footer, text="Start Timer", command=self.toggle_focus_timer, bg=BLUE, fg="white", activebackground=BLUE_ACTIVE, relief="flat", bd=0, padx=12, pady=6)
        self.focus_timer_button.pack(side="right", padx=(8, 0))
        tk.Label(footer, textvariable=self.focus_timer, bg="#18232d", fg=BLUE_ACTIVE, font=("Segoe UI", 18, "bold")).pack(side="right", padx=(0, 10))
        self.fit_focus_text()
        self.focus_autosave()
        self.focus_timer_tick()

    def fit_focus_text(self):
        if not self.focus_task_box or not self.focus_task_font: return
        text = self.focus_task_box.get("1.0", "end-1c").strip()
        width = max(self.focus_card.winfo_width() - 90, 420)
        chars_per_line = max(width // 28, 18)
        lines = max(1, (len(text) // chars_per_line) + 1)
        size = max(22, min(58, int(58 - max(0, len(text) - 35) / 18 - max(0, lines - 3) * 5)))
        self.focus_task_font.configure(size=size)
        if self.focus_task_box:
            self.focus_task_box.tag_add("center", "1.0", "end")

    def focus_changed(self):
        self.fit_focus_text()
        self.save_focus_notes()

    def resize_subnote(self):
        if not self.focus_subnote_box: return
        line_count = int(self.focus_subnote_box.index("end-1c").split(".")[0])
        self.focus_subnote_box.configure(height=max(1, min(4, line_count)))

    def focus_autosave(self):
        if self.focus_card and self.focus_card.winfo_exists():
            self.save_focus_notes()
            self.focus_card.after(1000, self.focus_autosave)

    def toggle_focus_timer(self):
        if self.focus_timer_running:
            self.focus_timer_total += time.time() - self.focus_timer_started
            self.focus_timer_running = False
            self.focus_timer_button.configure(text="Resume Timer")
        else:
            self.focus_timer_started = time.time()
            self.focus_timer_running = True
            self.focus_timer_button.configure(text="Pause Timer")

    def focus_timer_tick(self):
        if not self.focus_card or not self.focus_card.winfo_exists(): return
        total = self.focus_timer_total + (time.time() - self.focus_timer_started if self.focus_timer_running else 0)
        self.focus_timer.set(human_time(total))
        self.focus_card.after(500, self.focus_timer_tick)

    def next_focus_task(self):
        self.save_focus_notes()
        task = self.focus_task_box.get("1.0", "end-1c").strip()
        subnote = self.focus_subnote_box.get("1.0", "end-1c").strip()
        if task or subnote:
            path = self.focus_notes_path().with_name("task_history.json")
            try:
                history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            except (OSError, json.JSONDecodeError):
                history = []
            history.append({"task": task, "subnote": subnote, "completed": dt.datetime.now().isoformat(timespec="seconds")})
            temp = path.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(history[-50:], indent=2), encoding="utf-8"); temp.replace(path)
            except OSError:
                pass
        self.focus_task_box.delete("1.0", "end")
        self.focus_subnote_box.delete("1.0", "end")
        self.focus_timer_total = 0.0
        self.focus_timer_started = time.time()
        self.focus_timer_running = False
        self.focus_timer_button.configure(text="Start Timer")
        self.focus_timer.set("00:00:00")
        self.focus_changed()

    def focus_notes_path(self):
        return (self.session / "focus_notes.json") if self.session else (ROOT / "focus_notes.json")

    def load_focus_notes(self):
        path = self.focus_notes_path()
        try: return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): return {}

    def save_focus_notes(self):
        if not self.focus_task_box or not self.focus_subnote_box: return
        data = {"task": self.focus_task_box.get("1.0", "end-1c").strip(), "subnote": self.focus_subnote_box.get("1.0", "end-1c").strip(), "updated": dt.datetime.now().isoformat(timespec="seconds")}
        path = self.focus_notes_path(); temp = path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data, indent=2), encoding="utf-8"); temp.replace(path)
        except OSError:
            pass

    def close_focus_card(self):
        self.save_focus_notes()
        if self.focus_card: self.focus_card.destroy()
        self.focus_card = None

    def tick(self):
        if self.running and self.session: self.after(1000, self.tick); return
        self.after(1000, self.tick)

    def close(self):
        if self.running and not messagebox.askyesno(APP_NAME, "Stop this capture and close CatLapse?"): return
        self.close_focus_card()
        self.stop_event.set(); self.destroy()


if __name__ == "__main__":
    _mutex = acquire_instance_mutex()
    if _mutex:
        try:
            app = CatLapse(); app.update_estimate(); app.mainloop()
        finally:
            release_instance_mutex(_mutex)
