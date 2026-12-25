import asyncio
import json
import socket
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import websockets
import edge_tts
import os
import sys
import tempfile
import pygame
import uuid
import winreg
import pystray
from PIL import Image, ImageDraw
import requests
import urllib.request
import subprocess
import ssl
import urllib3
import zipfile
import re

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
ssl._create_default_https_context = ssl._create_unverified_context

# ================= 隐藏命令行窗口补丁 =================
_CREATE_NO_WINDOW = 0x08000000
_original_popen = subprocess.Popen

def _patched_popen(*args, **kwargs):
    if sys.platform == "win32":
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
    return _original_popen(*args, **kwargs)

subprocess.Popen = _patched_popen
# ======================================================

# ================= 配置区 =================
BASE_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
DATA_DIR = r"C:\ClassroomShout"
NODE_PORTABLE_DIR = os.path.join(BASE_DIR, "node")
NODE_EXE = os.path.join(NODE_PORTABLE_DIR, "node.exe")
NODE_VERSION = "v20.18.0"
NODE_ZIP_URL = f"https://npmmirror.com/mirrors/node/{NODE_VERSION}/node-{NODE_VERSION}-win-x64.zip"
BRIDGE_JS = os.path.join(BASE_DIR, "goeasy_bridge.js")
BRIDGE_JS_URL = "https://raw.githubusercontent.com/LWY2010/shout-server/main/goeasy_bridge.js"
BRIDGE_PORT_FILE = os.path.join(DATA_DIR, "bridge_port.txt")
BRIDGE_PORT_START = 19000
GITHUB_REPO = "LWY2010/shout-server"
CURRENT_VERSION = "2.0.0"
STARTUP_AUTO_CLOSE_DEFAULT = False
STARTUP_WINDOW_SECONDS = 5
# =========================================

VOICE = "zh-CN-XiaoxiaoNeural"
GRADES = ["高一", "高二", "高三"]
CLASS_NUMS = list(range(1, 17))

pygame.mixer.init()
current_play_id = 0
play_id_lock = threading.Lock()

APP_NAME = "ClassroomScreen"
MIN_DISPLAY_SECONDS = 20
SINGLE_INSTANCE_PORT = 18888


def normalize_custom_key(key):
    return re.sub(r"[^a-z0-9]", "", (key or "").lower())[:16]


def channel_from_room(room_id, custom_key=None):
    for prefix, code in (("高一", "g1"), ("高二", "g2"), ("高三", "g3")):
        if room_id and room_id.startswith(prefix):
            num = room_id[len(prefix):].replace("班", "")
            if num.isdigit():
                return f"{code}_{num}"
    key = normalize_custom_key(custom_key)
    return f"custom_{key}"


def get_bridge_port():
    if os.path.exists(BRIDGE_PORT_FILE):
        try:
            with open(BRIDGE_PORT_FILE, "r", encoding="utf-8") as f:
                p = int(f.read().strip())
                if 1024 <= p <= 65535:
                    return p
        except Exception:
            pass
    return BRIDGE_PORT_START


def check_update(exe_name="screen.exe"):
    log_path = os.path.join(DATA_DIR, "update_log.txt")

    def write_log(msg):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        except Exception:
            pass

    try:
        time.sleep(5)
        api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        resp = requests.get(api_url, timeout=10, verify=False)
        if resp.status_code != 200:
            return
        data = resp.json()
        latest_version = data.get("tag_name", "").lstrip("v")
        if not latest_version or latest_version == CURRENT_VERSION:
            return
        download_url = None
        for asset in data.get("assets", []):
            if asset["name"] == exe_name:
                download_url = asset["browser_download_url"]
                break
        if not download_url:
            return
        ans = messagebox.askyesno("发现新版本", f"检测到新版本 {latest_version}，是否立即下载更新？")
        if not ans:
            return
        fast_url = download_url.replace("github.com", "ghfast.top/https://github.com")
        temp_exe = os.path.join(tempfile.gettempdir(), f"new_{exe_name}")
        urllib.request.urlretrieve(fast_url, temp_exe)
        write_log("下载完成")
        ans2 = messagebox.askyesno("下载完成", "新版本已下载完毕。\n点击“是”将立即重启并应用更新。")
        if not ans2:
            return
        current_exe_path = sys.executable
        bat_path = os.path.join(tempfile.gettempdir(), "update_screen.bat")
        bat_content = f"""
@echo off
ping 127.0.0.1 -n 3 > nul
taskkill /f /im "{exe_name}" > nul 2>&1
ping 127.0.0.1 -n 3 > nul
del /f /q "{current_exe_path}" > nul 2>&1
move /y "{temp_exe}" "{current_exe_path}" > nul 2>&1
set PYINSTALLER_RESET_ENVIRONMENT=1
start "" "{current_exe_path}"
del "%~f0"
"""
        with open(bat_path, "w", encoding="gbk") as f:
            f.write(bat_content)
        subprocess.Popen(bat_path, shell=True)
        os._exit(0)
    except Exception:
        pass


def try_acquire_single_instance():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        s.listen(1)
        return s, True
    except OSError:
        try:
            s.close()
        except Exception:
            pass
        return None, False


def notify_existing_instance():
    try:
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.settimeout(2)
        c.connect(("127.0.0.1", SINGLE_INSTANCE_PORT))
        c.send(b"SHOW")
        c.close()
    except Exception:
        pass


def ensure_data_dir():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except Exception:
        pass


def get_config_path():
    ensure_data_dir()
    return os.path.join(DATA_DIR, "room.json")


def get_auth_path():
    ensure_data_dir()
    return os.path.join(DATA_DIR, "auth.dat")


def load_password():
    path = get_auth_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                pwd = f.read().strip()
                if pwd:
                    return pwd
        except Exception:
            pass
    return "01180204"


def load_room():
    path = get_config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
                rid = d.get("room_id")
                ck = d.get("custom_key")
                if rid:
                    return rid, ck
        except Exception:
            pass
    return None, None


def save_room(room_id, custom_key=None):
    try:
        path = get_config_path()
        d = {}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
        d["room_id"] = room_id
        d["custom_key"] = custom_key
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def load_auto_close():
    path = get_config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
                return bool(d.get("auto_close", STARTUP_AUTO_CLOSE_DEFAULT))
        except Exception:
            pass
    return STARTUP_AUTO_CLOSE_DEFAULT


def save_auto_close(val):
    try:
        path = get_config_path()
        d = {}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
        d["auto_close"] = bool(val)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def clear_room():
    try:
        path = get_config_path()
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def is_autostart_enabled():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_QUERY_VALUE)
        try:
            winreg.QueryValueEx(key, APP_NAME)
            winreg.CloseKey(key)
            return True
        except FileNotFoundError:
            winreg.CloseKey(key)
            return False
    except Exception:
        return False


def set_autostart(enable=True):
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        if enable:
            if getattr(sys, "frozen", False):
                exe_path = sys.executable
            else:
                exe_path = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, exe_path)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


def make_tray_image():
    img = Image.new("RGB", (64, 64), color="black")
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, 52, 52], fill="#FFD700")
    d.rectangle([20, 20, 44, 44], fill="black")
    return img


def run_tray(app):
    def on_show(icon, item):
        app.root.after(0, app.bring_to_front)

    def on_switch(icon, item):
        app.root.after(0, app.reset_room)

    def on_quit(icon, item):
        try:
            icon.stop()
        except Exception:
            pass
        try:
            app.root.quit()
            app.root.destroy()
        except Exception:
            pass

    menu = pystray.Menu(
        pystray.MenuItem("显示主窗口", on_show),
        pystray.MenuItem("切换班级/密钥", on_switch),
        pystray.MenuItem("退出程序", on_quit)
    )
    icon = pystray.Icon("ClassroomScreen", make_tray_image(), "教室大屏", menu)
    app.tray_icon = icon
    icon.run()


def _node_available():
    return os.path.exists(NODE_EXE)


def ensure_node_portable():
    if _node_available():
        return True
    try:
        os.makedirs(NODE_PORTABLE_DIR, exist_ok=True)
        zip_path = os.path.join(tempfile.gettempdir(), "node_portable.zip")
        urllib.request.urlretrieve(NODE_ZIP_URL, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(NODE_PORTABLE_DIR)
        extracted = os.path.join(NODE_PORTABLE_DIR, f"node-{NODE_VERSION}-win-x64")
        if os.path.isdir(extracted):
            import shutil
            for item in os.listdir(extracted):
                src = os.path.join(extracted, item)
                dst = os.path.join(NODE_PORTABLE_DIR, item)
                if os.path.exists(dst):
                    if os.path.isdir(dst):
                        shutil.rmtree(dst)
                    else:
                        os.remove(dst)
                os.rename(src, dst)
            os.rmdir(extracted)
        try:
            os.remove(zip_path)
        except Exception:
            pass
        return _node_available()
    except Exception:
        return False


def ensure_bridge_js():
    if os.path.exists(BRIDGE_JS):
        return True
    try:
        os.makedirs(os.path.dirname(BRIDGE_JS), exist_ok=True)
        urllib.request.urlretrieve(BRIDGE_JS_URL, BRIDGE_JS)
        return True
    except Exception:
        return False


def ensure_bridge_deps():
    npm_cmd = os.path.join(NODE_PORTABLE_DIR, "npm.cmd")
    if not os.path.exists(npm_cmd):
        return False
    try:
        subprocess.run(
            [npm_cmd, "install", "--no-audit", "--no-fund"],
            cwd=os.path.dirname(BRIDGE_JS),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120
        )
        return True
    except Exception:
        return False


def try_send_switch(channel):
    try:
        import websocket
        port = get_bridge_port()
        ws = websocket.create_connection(f"ws://127.0.0.1:{port}", timeout=2)
        ws.send(json.dumps({"cmd": "switch", "channel": channel}))
        ws.close()
        return True
    except Exception:
        return False


def ensure_bridge(channel):
    port = get_bridge_port()
    try:
        s = socket.socket()
        s.settimeout(1)
        s.connect(("127.0.0.1", port))
        s.close()
        try_send_switch(channel)
        return True
    except Exception:
        pass

    if not ensure_node_portable():
        return False
    if not ensure_bridge_js():
        return False
    ensure_bridge_deps()

    try:
        subprocess.Popen(
            [NODE_EXE, BRIDGE_JS, channel, str(BRIDGE_PORT_START), BRIDGE_PORT_FILE],
            cwd=os.path.dirname(BRIDGE_JS),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        time.sleep(2)
        return True
    except Exception:
        return False


class ScreenApp:
    def __init__(self):
        self.single_sock, is_first = try_acquire_single_instance()
        if not is_first:
            notify_existing_instance()
            sys.exit(0)

        threading.Thread(target=check_update, args=("screen.exe",), daemon=True).start()

        self.root = tk.Tk()
        self.root.title(f"班级大屏 v{CURRENT_VERSION}")
        self.root.configure(bg="black")

        self.room_id, self.custom_key = load_room()
        self.sender_label = None
        self.label = None
        self.ws = None
        self.state_label = None
        self.tray_icon = None
        self.startup_done = True
        self.ack_btn = None

        self.root.protocol("WM_DELETE_WINDOW", self.on_close_attempt)

        if "--reset" in sys.argv:
            clear_room()
            self.room_id = None
            self.custom_key = None

        if self.room_id is None:
            self.show_select_window()
        else:
            self.show_startup_window()

        self.root.bind("<Escape>", lambda e: self.hide())

        threading.Thread(target=run_tray, args=(self,), daemon=True).start()
        threading.Thread(target=self.connect, daemon=True).start()
        threading.Thread(target=self.listen_single_signal, daemon=True).start()

        if self.room_id:
            threading.Thread(target=ensure_bridge, args=(self.current_channel(),), daemon=True).start()

        self.root.mainloop()

    def current_channel(self):
        return channel_from_room(self.room_id, self.custom_key)

    def listen_single_signal(self):
        while True:
            try:
                conn, _ = self.single_sock.accept()
                try:
                    data = conn.recv(16)
                except Exception:
                    data = b""
                try:
                    conn.close()
                except Exception:
                    pass
                if data == b"SHOW":
                    self.root.after(0, self.bring_to_front)
            except Exception:
                break

    def bring_to_front(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(800, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
        except Exception:
            pass

    def on_close_attempt(self):
        if not self.startup_done:
            self.close_startup()
        else:
            self.hide()

    def show_select_window(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.root.geometry("520x460")
        self.root.resizable(False, False)
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = (sw - 520) // 2, (sh - 460) // 2
        self.root.geometry(f"520x460+{x}+{y}")
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(500, lambda: self.root.attributes("-topmost", False))

        tk.Label(self.root, text="请选择本教室的班级", font=("微软雅黑", 16, "bold"), fg="white", bg="black").pack(pady=15)

        row = tk.Frame(self.root, bg="black")
        row.pack(pady=6)

        self.grade_var = tk.StringVar(value="高一")
        ttk.Combobox(row, textvariable=self.grade_var, values=GRADES, state="readonly", font=("微软雅黑", 12), width=6).pack(side="left", padx=6)

        self.num_var = tk.StringVar(value="1班")
        ttk.Combobox(row, textvariable=self.num_var, values=[f"{n}班" for n in CLASS_NUMS], state="readonly", font=("微软雅黑", 12), width=6).pack(side="left", padx=6)

        tk.Label(self.root, text="或自定义地点名称（如：文体卫、航模社团）", font=("微软雅黑", 11), fg="gray", bg="black").pack(pady=(12, 0))
        self.custom_name_var = tk.StringVar()
        tk.Entry(self.root, textvariable=self.custom_name_var, font=("微软雅黑", 12), width=22).pack(pady=4)

        tk.Label(self.root, text="自定义密钥（小写字母/数字，如 wtwx）：", font=("微软雅黑", 10), fg="gray", bg="black").pack()
        self.custom_key_var = tk.StringVar()
        tk.Entry(self.root, textvariable=self.custom_key_var, font=("微软雅黑", 12), width=22).pack(pady=4)

        tk.Button(self.root, text="确定", font=("微软雅黑", 13), width=10, bg="#4CAF50", fg="white", command=self.confirm_room).pack(pady=15)

    def confirm_room(self):
        custom_name = self.custom_name_var.get().strip()
        custom_key = normalize_custom_key(self.custom_key_var.get())
        if custom_name:
            if not custom_key:
                messagebox.showwarning("提示", "自定义大屏必须填写密钥")
                return
            rid = custom_name
            ck = custom_key
        else:
            rid = f"{self.grade_var.get()}{self.num_var.get()}"
            ck = None
        save_room(rid, ck)
        self.room_id = rid
        self.custom_key = ck
        for w in self.root.winfo_children():
            w.destroy()
        self.show_startup_window()
        threading.Thread(target=ensure_bridge, args=(self.current_channel(),), daemon=True).start()

    def show_startup_window(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.root.geometry("480x420")
        self.root.resizable(False, False)
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = (sw - 480) // 2, (sh - 420) // 2
        self.root.geometry(f"480x420+{x}+{y}")
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.focus_force()
        self.root.after(1000, lambda: self.root.attributes("-topmost", False))

        tk.Label(self.root, text="✅ 教室大屏已启动", font=("微软雅黑", 16, "bold"), fg="white", bg="black").pack(pady=(15, 4))
        tk.Label(self.root, text=f"班级：{self.room_id}", font=("微软雅黑", 13, "bold"), fg="#FFD700", bg="black").pack(pady=4)
        if self.custom_key:
            tk.Label(self.root, text=f"自定义密钥：{self.custom_key}", font=("微软雅黑", 12, "bold"), fg="#00FFCC", bg="black").pack(pady=2)
            tk.Label(self.root, text="请把密钥告诉教师端管理员", font=("微软雅黑", 9), fg="gray", bg="black").pack()

        self.state_label = tk.Label(self.root, text="正在连接云端...", font=("微软雅黑", 11), fg="orange", bg="black")
        self.state_label.pack(pady=8)

        self.autostart_var = tk.BooleanVar(value=is_autostart_enabled())
        tk.Checkbutton(self.root, text="开机自动启动", variable=self.autostart_var,
                       font=("微软雅黑", 11), fg="white", bg="black",
                       selectcolor="#333", activebackground="black",
                       activeforeground="white").pack(pady=4)

        self.auto_close_var = tk.BooleanVar(value=load_auto_close())
        tk.Checkbutton(self.root, text="5秒后自动关闭此提示窗口", variable=self.auto_close_var,
                       font=("微软雅黑", 10), fg="white", bg="black",
                       selectcolor="#333", activebackground="black",
                       activeforeground="white",
                       command=self.on_auto_close_toggle).pack(pady=2)

        btn_row = tk.Frame(self.root, bg="black")
        btn_row.pack(pady=6)
        tk.Button(btn_row, text="关闭提示，进入后台", font=("微软雅黑", 11), bg="#4CAF50", fg="white",
                  command=self.close_startup).pack(side="left", padx=5)
        tk.Button(btn_row, text="重新选择班级", font=("微软雅黑", 11), bg="#FF9800", fg="white",
                  command=self.reset_room).pack(side="left", padx=5)

        tk.Label(self.root, text="关闭窗口不会退出，程序会隐藏到右下角托盘继续运行",
                 font=("微软雅黑", 9), fg="gray", bg="black").pack(pady=(0, 6))

        self.startup_done = False
        if self.auto_close_var.get():
            self.root.after(STARTUP_WINDOW_SECONDS * 1000, self._auto_close_startup)

    def on_auto_close_toggle(self):
        save_auto_close(self.auto_close_var.get())

    def _auto_close_startup(self):
        if not self.startup_done and self.auto_close_var.get():
            self.close_startup()

    def close_startup(self):
        self.startup_done = True
        try:
            set_autostart(self.autostart_var.get())
        except Exception:
            pass
        for w in self.root.winfo_children():
            w.destroy()

        self.sender_label = tk.Label(self.root, text="", font=("微软雅黑", 28, "bold"), fg="#90EE90", bg="black")
        self.sender_label.pack(side="top", pady=(40, 0))

        self.label = tk.Label(self.root, text="", font=("微软雅黑", 72, "bold"), fg="yellow", bg="black", wraplength=1700, justify="center")
        self.label.pack(expand=True)
        self.root.withdraw()

        try:
            if self.tray_icon:
                self.tray_icon.notify("教室大屏已在后台运行。右键托盘图标可退出或切换班级。", "教室大屏")
        except Exception:
            pass

    def reset_room(self):
        pwd = simpledialog.askstring("请输入管理密码", "清除配置需要密码，请联系管理员：", show="*", parent=self.root)
        if pwd is None:
            return
        if pwd != load_password():
            messagebox.showerror("错误", "密码错误")
            return
        if not messagebox.askyesno("确认", "确定要清除当前班级配置，重新选择吗？"):
            return
        clear_room()
        self.room_id = None
        self.custom_key = None
        self.root.deiconify()
        self.show_select_window()

    def set_state_online(self):
        if self.state_label and self.state_label.winfo_exists():
            self.state_label.config(text="✅ 已连接云端", fg="green")

    def connect(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._listen())

    async def _listen(self):
        while True:
            try:
                if not self.room_id:
                    await asyncio.sleep(1)
                    continue
                channel = self.current_channel()
                ensure_bridge(channel)
                port = get_bridge_port()
                ws_url = f"ws://127.0.0.1:{port}"
                async with websockets.connect(ws_url) as ws:
                    self.ws = ws
                    self.root.after(0, self.set_state_online)
                    async for raw in ws:
                        try:
                            payload = json.loads(raw)
                        except Exception:
                            continue
                        text = payload.get("text", "")
                        sender = payload.get("sender", "")
                        if text:
                            self.root.after(0, lambda t=text, s=sender: self.show(t, s))
            except Exception:
                if self.state_label and self.state_label.winfo_exists():
                    self.root.after(0, lambda: self.state_label.config(text="连接断开，重试中...", fg="red"))
                await asyncio.sleep(3)

    def calc_font_and_wrap(self, text):
        n = len(text)
        if n <= 3:
            size = 160
        elif n <= 6:
            size = 130
        elif n <= 10:
            size = 110
        elif n <= 20:
            size = 85
        elif n <= 35:
            size = 65
        elif n <= 60:
            size = 50
        elif n <= 100:
            size = 38
        else:
            size = 30
        return size, self.root.winfo_screenwidth() - 200

    def show(self, text, sender=""):
        if not self.label:
            return
        size, wrap = self.calc_font_and_wrap(text)
        if self.sender_label and self.sender_label.winfo_exists():
            self.sender_label.config(text=f"来自 {sender}" if sender else "")
        self.label.config(text=text, font=("微软雅黑", size, "bold"), wraplength=wrap, justify="center")
        self.root.deiconify()
        self.root.attributes("-fullscreen", True)
        self.root.lift()
        self.root.focus_force()
        if self.ack_btn:
            try:
                self.ack_btn.destroy()
            except Exception:
                pass
            self.ack_btn = None
        self.ack_btn = tk.Button(self.root, text="我知道了 ✓", font=("微软雅黑", 18, "bold"), bg="#4CAF50", fg="white", activebackground="#45a049", activeforeground="white", padx=30, pady=15, command=self.acknowledge)
        self.ack_btn.place(relx=0.97, rely=0.95, anchor="se")
        self.ack_btn.lift()
        threading.Thread(target=self.play_and_wait, args=(text,), daemon=True).start()

    def acknowledge(self):
        global current_play_id
        with play_id_lock:
            current_play_id += 1
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        self.root.after(0, self.hide)

    def play_and_wait(self, text):
        global current_play_id
        with play_id_lock:
            current_play_id += 1
            my_id = current_play_id
        start_time = time.time()
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        tmp = None
        try:
            tmp = os.path.join(tempfile.gettempdir(), f"shout_{uuid.uuid4().hex}.mp3")
            async def _tts():
                communicate = edge_tts.Communicate(text, VOICE)
                await communicate.save(tmp)
            asyncio.run(_tts())
            with play_id_lock:
                if my_id != current_play_id:
                    if tmp and os.path.exists(tmp):
                        try:
                            os.remove(tmp)
                        except Exception:
                            pass
                    return
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass
            pygame.mixer.music.load(tmp)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                with play_id_lock:
                    if my_id != current_play_id:
                        pygame.mixer.music.stop()
                        break
                pygame.time.Clock().tick(10)
            with play_id_lock:
                if my_id != current_play_id:
                    return
            elapsed = time.time() - start_time
            remain = MIN_DISPLAY_SECONDS - elapsed
            while remain > 0:
                time.sleep(0.2)
                remain -= 0.2
                with play_id_lock:
                    if my_id != current_play_id:
                        return
            with play_id_lock:
                if my_id == current_play_id:
                    self.root.after(0, self.hide)
        except Exception:
            elapsed = time.time() - start_time
            remain = MIN_DISPLAY_SECONDS - elapsed
            while remain > 0:
                time.sleep(0.2)
                remain -= 0.2
                with play_id_lock:
                    if my_id != current_play_id:
                        return
            with play_id_lock:
                if my_id == current_play_id:
                    self.root.after(0, self.hide)
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass

    def hide(self):
        if self.ack_btn:
            try:
                self.ack_btn.destroy()
            except Exception:
                pass
            self.ack_btn = None
        self.root.attributes("-fullscreen", False)
        self.root.withdraw()


if __name__ == "__main__":
    ScreenApp()
