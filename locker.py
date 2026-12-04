import ctypes
import hashlib
import json
import os
import sys
import threading
import time
import tkinter as tk
import socket
import uuid
import subprocess

# Значения по умолчанию (перезаписываются из lock_config.json)
PASSWORD = "1234"
PASSWORD_HASH = ""
TITLE = "Windows заблокирован"
THREAT_TEXT = ""
ATTEMPT_DELAY_SECONDS = 60

BLOCKED_APPS = [
    "taskmgr.exe", "cmd.exe", "powershell.exe", "powershell_ise.exe",
    "regedit.exe", "mmc.exe", "msconfig.exe", "ProcessHacker.exe",
    "iexplore.exe", "SystemSettings.exe", "ApplicationFrameHost.exe",
    "Control.exe", "explorer.exe"
]

AUTOSTART_BY_DEFAULT = True
BG_COLOR = "#000000"
FG_COLOR = "#ffffff"
ERROR_COLOR = "#ff5555"
IS_WINDOWS = os.name == "nt"

def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)

def load_config():
    global PASSWORD, PASSWORD_HASH, TITLE, THREAT_TEXT, ATTEMPT_DELAY_SECONDS, BLOCKED_APPS
    path = resource_path("lock_config.json")
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        return
    
    PASSWORD_HASH = cfg.get("password_hash", PASSWORD_HASH)
    if cfg.get("password_hash"):
        PASSWORD = ""
    
    TITLE = cfg.get("title", TITLE)
    THREAT_TEXT = cfg.get("threat_text", "")
    ATTEMPT_DELAY_SECONDS = int(cfg.get("attempt_delay_seconds", ATTEMPT_DELAY_SECONDS))
    if isinstance(cfg.get("blocked_apps"), list):
        BLOCKED_APPS = [str(x) for x in cfg["blocked_apps"]]

def state_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "PCLocker")
    try:
        os.makedirs(folder, exist_ok=True)
    except Exception:
        folder = base
    key = hashlib.sha256((get_password_hash() + TITLE).encode("utf-8")).hexdigest()[:12]
    return os.path.join(folder, f"state_{key}.json")

def load_state() -> dict:
    try:
        with open(state_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_state(state: dict):
    try:
        with open(state_path(), "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception:
        pass

def get_password_hash() -> str:
    if PASSWORD_HASH:
        return PASSWORD_HASH.strip().lower()
    return hashlib.sha256(PASSWORD.encode("utf-8")).hexdigest()

def check_password(candidate: str) -> bool:
    return hashlib.sha256(candidate.encode("utf-8")).hexdigest() == get_password_hash()

# ----------------------------------------------------------------------------
# Сбор информации о ПК
# ----------------------------------------------------------------------------
def get_sys_info():
    info = {}
    try:
        info["pc_name"] = socket.gethostname()
    except:
        info["pc_name"] = "Unknown"
    try:
        info["user_name"] = os.getlogin()
    except:
        info["user_name"] = "Unknown"
    try:
        ip = socket.gethostbyname(socket.gethostname())
        info["ip"] = ip
    except:
        info["ip"] = "127.0.0.1"
    try:
        mac = ':'.join(['{:02x}'.format((uuid.getnode() >> ele) & 0xff) for ele in range(0,8*6,8)][::-1])
        info["mac"] = mac.upper()
    except:
        info["mac"] = "00:00:00:00:00:00"
    wifi = "Не подключен"
    try:
        res = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, encoding='cp866')
        for line in res.stdout.split('\n'):
            if "SSID" in line and "BSSID" not in line:
                wifi = line.split(":", 1)[1].strip()
                break
    except:
        pass
    info["wifi"] = wifi
    return info

# ----------------------------------------------------------------------------
# Блокировка клавиш
# ----------------------------------------------------------------------------
class KeyBlocker:
    def __init__(self):
        self._hook = None
        self._thread = None
        self._running = False

    def start(self):
        if not IS_WINDOWS:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._running = True
        self._thread.start()

    def stop(self):
        self._running = False

    def _run(self):
        import ctypes.wintypes as wintypes
        WH_KEYBOARD_LL = 13
        VK_TAB, VK_ESCAPE, VK_DELETE = 0x09, 0x1B, 0x2E
        VK_LWIN, VK_RWIN = 0x5B, 0x5C
        VK_MENU, VK_LMENU, VK_RMENU = 0x12, 0xA4, 0xA5
        VK_CONTROL, VK_LCONTROL, VK_RCONTROL = 0x11, 0xA2, 0xA3
        VK_SHIFT, VK_LSHIFT, VK_RSHIFT = 0x10, 0xA0, 0xA1
        VK_F4, VK_F11 = 0x73, 0x7A
        
        BLOCKED_VK = {
            VK_TAB, VK_ESCAPE, VK_DELETE, VK_LWIN, VK_RWIN,
            VK_MENU, VK_LMENU, VK_RMENU, VK_CONTROL, VK_LCONTROL, 
            VK_RCONTROL, VK_SHIFT, VK_LSHIFT, VK_RSHIFT, VK_F4, VK_F11
        }

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
            ]

        LOWLEVELKEYBOARDPROC = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, ctypes.POINTER(KBDLLHOOKSTRUCT))

        def low_level_handler(nCode, wParam, lParam):
            if nCode == 0 and lParam[0].vkCode in BLOCKED_VK:
                return 1
            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        self._pointer = LOWLEVELKEYBOARDPROC(low_level_handler)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._pointer, kernel32.GetModuleHandleW(None), 0)

        msg = wintypes.MSG()
        while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None

# ----------------------------------------------------------------------------
# Блокировка программ
# ----------------------------------------------------------------------------
class AppBlocker:
    def __init__(self, names):
        self._names = {n.lower() for n in names}
        self._thread = None
        self._running = False

    def start(self):
        if not IS_WINDOWS or not self._names:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _run(self):
        import ctypes.wintypes as wintypes
        TH32CS_SNAPPROCESS = 0x00000002
        PROCESS_TERMINATE = 0x0001
        MAX_PATH = 260

        class PROCESSENTRY32(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.POINTER(wintypes.ULONG)),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * MAX_PATH),
            ]

        kernel32 = ctypes.windll.kernel32

        while self._running:
            snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
            if snap and snap != -1:
                entry = PROCESSENTRY32()
                entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
                if kernel32.Process32First(snap, ctypes.byref(entry)):
                    while True:
                        try:
                            name = entry.szExeFile.decode("latin-1").lower()
                        except Exception:
                            name = ""
                        if name in self._names:
                            h = kernel32.OpenProcess(PROCESS_TERMINATE, False, entry.th32ProcessID)
                            if h:
                                kernel32.TerminateProcess(h, 1)
                                kernel32.CloseHandle(h)
                        if not kernel32.Process32Next(snap, ctypes.byref(entry)):
                            break
                kernel32.CloseHandle(snap)
            time.sleep(0.4)

# ----------------------------------------------------------------------------
# Окно блокировки
# ----------------------------------------------------------------------------
class LockScreen:
    def __init__(self):
        self.root = tk.Tk()
        self.blocker = KeyBlocker()
        self.app_blocker = AppBlocker(BLOCKED_APPS)
        self.state = load_state()
        self._last_error = ""
        
        self._make_fullscreen_topmost()
        self.blocker.start()
        self.app_blocker.start()
        
        self._show_splash()
        self.root.after(3000, self._show_main)
        
        self._enforce()
        self._tick()

    def _make_fullscreen_topmost(self):
        self.root.attributes("-fullscreen", True)
        self.root.attributes("-topmost", True)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG_COLOR)
        
        for seq in ("<Escape>", "<F11>", "<Alt-F4>", "<Alt-Tab>", "<Control-w>", "<Control-q>", "<Control-Escape>"):
            self.root.bind_all(seq, lambda e: "break")
            
        try:
            ctypes.windll.user32.SystemParametersInfoW(97, 1, None, 0)
        except:
            pass

    def _show_splash(self):
        self.splash_frame = tk.Frame(self.root, bg=BG_COLOR)
        self.splash_frame.pack(fill="both", expand=True)
        
        self.term_label = tk.Label(
            self.splash_frame, text="Booting Windows...\n", fg=FG_COLOR, bg=BG_COLOR,
            font=("Consolas", 12), justify="left", anchor="nw"
        )
        self.term_label.place(x=20, y=20, width=600, height=400)
        
        center_frame = tk.Frame(self.splash_frame, bg=BG_COLOR)
        center_frame.place(relx=0.5, rely=0.5, anchor="center")
        
        try:
            img_path = resource_path("img.png")
            if os.path.exists(img_path):
                self.photo = tk.PhotoImage(file=img_path)
                if self.photo.width() > 300:
                    subsample = self.photo.width() // 300
                    self.photo = self.photo.subsample(subsample, subsample)
                tk.Label(center_frame, image=self.photo, bg=BG_COLOR).pack()
            else:
                tk.Label(center_frame, text="[img.png не найден]", fg="red", bg=BG_COLOR).pack()
        except Exception as e:
            tk.Label(center_frame, text="[Ошибка загрузки img.png]", fg="red", bg=BG_COLOR).pack()
        
        tk.Label(
            center_frame, text="ВАС ЗАМЕТИЛИ", fg="#cccccc", bg=BG_COLOR,
            font=("Segoe UI", 28, "bold")
        ).pack(pady=(10, 0))
        
        self._info = get_sys_info()
        self._term_lines = [
            f"PC Name: {self._info['pc_name']}",
            f"User:    {self._info['user_name']}",
            f"IP:      {self._info['ip']}",
            f"MAC:     {self._info['mac']}",
            f"Wi-Fi:   {self._info['wifi']}"
        ]
        self._term_idx = 0
        self._update_terminal()

    def _update_terminal(self):
        if self._term_idx < len(self._term_lines):
            current_text = self.term_label.cget("text")
            self.term_label.config(text=current_text + self._term_lines[self._term_idx] + "\n")
            self._term_idx += 1
            self.root.after(500, self._update_terminal)

    def _show_main(self):
        for w in self.root.winfo_children():
            w.destroy()
            
        container = tk.Frame(self.root, bg=BG_COLOR)
        container.pack(fill="both", expand=True)
        inner = tk.Frame(container, bg=BG_COLOR)
        inner.pack(expand=True)

        tk.Label(
            inner, text=TITLE, fg=FG_COLOR, bg=BG_COLOR,
            font=("Courier New", 22, "bold"), wraplength=1000, justify="center"
        ).pack(pady=(0, 30), padx=20)

        if THREAT_TEXT:
            tk.Label(
                inner, text=THREAT_TEXT, fg=FG_COLOR, bg=BG_COLOR,
                font=("Courier New", 12), wraplength=1000, justify="center"
            ).pack(pady=(0, 40), padx=20)

        input_frame = tk.Frame(inner, bg=BG_COLOR)
        input_frame.pack()
        
        self.entry = tk.Entry(
            input_frame, font=("Courier New", 16), width=30,
            bg="#000000", fg="#ffffff", insertbackground="#ffffff",
            relief="solid", highlightthickness=1, highlightbackground="#555555"
        )
        self.entry.pack(side="left", ipady=4)
        self.entry.bind("<Return>", lambda e: self._try_unlock())
        
        self.unlock_btn = tk.Button(
            input_frame, text="Подтвердить", font=("Courier New", 14),
            bg="#333333", fg="#ffffff", activebackground="#555555",
            activeforeground="#ffffff", relief="solid",
            command=self._try_unlock, padx=10, pady=4
        )
        self.unlock_btn.pack(side="left", padx=(10, 0))

        self.status = tk.Label(
            inner, text="", fg=ERROR_COLOR, bg=BG_COLOR,
            font=("Courier New", 12)
        )
        self.status.pack(pady=(20, 5))

        # НОВЫЙ ТАЙМЕР (появляется только при задержке)
        self.timer_label = tk.Label(
            inner, text="", fg="#ff5555", bg=BG_COLOR,
            font=("Courier New", 14, "bold")
        )
        self.timer_label.pack(pady=(0, 10))

        self.root.after(100, self.entry.focus_force)

    def _tick(self):
        try:
            now = time.time()
            next_attempt = self.state.get("next_attempt", 0)
            
            if now < next_attempt:
                # Идёт задержка: показываем таймер, блокируем ввод
                if hasattr(self, "entry"):
                    self.entry.config(state="disabled")
                    self.unlock_btn.config(state="disabled")
                    self.status.config(text="Неверный пароль!")
                    
                    # Обновляем таймер внизу
                    remaining = next_attempt - now
                    m, s = divmod(int(remaining), 60)
                    self.timer_label.config(text=f"До следующей попытки: {m:02d}:{s:02d}")
                
                self.root.after(1000, self._tick)
                return
            
            # Задержка закончилась: разрешаем ввод, скрываем таймер
            if hasattr(self, "entry"):
                self.entry.config(state="normal")
                self.unlock_btn.config(state="normal")
                self.timer_label.config(text="")
                
                # Показываем ошибку, если она была, но уже можно вводить
                if self._last_error:
                    self.status.config(text=self._last_error)
                else:
                    self.status.config(text="")
                    
                if self.entry.focus_get() is None:
                    self.entry.focus_force()
            self.root.after(1000, self._tick)
        except tk.TclError:
            return

    def _enforce(self):
        try:
            self.root.attributes("-topmost", True)
            self.root.lift()
            if hasattr(self, "entry") and self.entry.focus_get() is None:
                self.entry.focus_force()
        except tk.TclError:
            return
        self.root.after(700, self._enforce)

    def _try_unlock(self):
        if not hasattr(self, "entry"): return
        now = time.time()
        if now < self.state.get("next_attempt", 0):
            return
            
        if check_password(self.entry.get()):
            self._unlock()
        else:
            self.entry.delete(0, tk.END)
            self._last_error = "Неверный пароль."
            
            if ATTEMPT_DELAY_SECONDS > 0:
                self.state["next_attempt"] = time.time() + ATTEMPT_DELAY_SECONDS
                save_state(self.state)
                # Мгновенно запускаем тик, чтобы сразу обновить интерфейс
                self.root.after(10, self._tick)

    def _unlock(self):
        try:
            uninstall_autostart()
        except Exception:
            pass
        try:
            save_state({})
        except Exception:
            pass
        try:
            ctypes.windll.user32.SystemParametersInfoW(97, 0, None, 0)
        except:
            pass
            
        self.blocker.stop()
        self.app_blocker.stop()
        self.root.overrideredirect(False)
        self.root.destroy()

    def run(self):
        self.root.mainloop()

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "PCLocker"

def _autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    script = os.path.abspath(__file__)
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    return f'"{exe}" "{script}"'

def install_autostart(verbose: bool = True):
    if not IS_WINDOWS: return
    import winreg
    cmd = _autostart_command()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
    if verbose: print("Автозапуск включён.")

def ensure_autostart():
    if not IS_WINDOWS: return
    import winreg
    cmd = _autostart_command()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            existing, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
        if existing == cmd: return
    except FileNotFoundError:
        pass
    try:
        install_autostart(verbose=False)
    except Exception:
        pass

def uninstall_autostart():
    if not IS_WINDOWS: return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_VALUE_NAME)
    except FileNotFoundError:
        pass

def handle_cli_and_maybe_exit():
    if len(sys.argv) <= 1: return
    arg = sys.argv[1].lower()
    if arg in ("--hash", "-h"):
        pwd = sys.argv[2] if len(sys.argv) > 2 else PASSWORD
        print("SHA-256:", hashlib.sha256(pwd.encode("utf-8")).hexdigest())
        sys.exit(0)
    if arg == "--install":
        install_autostart()
        sys.exit(0)
    if arg == "--uninstall":
        uninstall_autostart()
        sys.exit(0)

if __name__ == "__main__":
    load_config()
    handle_cli_and_maybe_exit()
    if AUTOSTART_BY_DEFAULT:
        ensure_autostart()
    LockScreen().run()