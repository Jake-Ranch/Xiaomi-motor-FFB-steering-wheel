"""
config_gui.py — 小米关节电机 力控方向盘 配置界面
=====================================================================
移植自 CNC步进力控方向盘 项目的 steering_config_gui.py，主要区别：

  1. 参数换成【小米电机】的（K_SPRING / K_DAMPER / MAX_CURRENT / VIB_GAIN …），
     CNC 那套 damping_P / big_P / large_P / mini_curr 小米电机端完全不认。
  2. 串口下拉框按"名字含 CH340、跳过蓝牙"自动扫描（沿用手柄脚本的逻辑）。
  3. btn_map.txt 用 utf-8-sig 读写（免疫 BOM）+ 保留原有注释，只改值。
  4. 内嵌的是本项目的 gamepad_mapper.py（按文件路径加载，不依赖模块名）。
  5. 底部多了实时遥测：角度 / 力矩 / 实测电流 / 转速 / 按键 / 端口 / 帧数。
  6. 多了三个按钮：
       「📤 立即下发参数」—— 不重启就把当前参数通过 <CFG,...> 发给 ESP32
       「🗑 清除ESP32固化」—— 发 <RESET> 删掉 ESP32 板载 wheel_cfg.txt，
                               重启后回到 pinconfig.py 写死的值
       「📋 生成 pinconfig.py 片段」—— 把当前值排成可粘贴的配置，方便固化
  7. 下发的参数会【固化到 ESP32 本地】：板子收到 <CFG> 就写进 wheel_cfg.txt，
     开机自动读回（优先级高于 pinconfig.py），断电重启也不丢。

⚠️ 串口是独占的：本 GUI 一旦启动 Gamepad，别的程序（gamepad_mapper.py、
   串口调试助手、Thonny）就不能再用同一个口了；反之亦然。

依赖：tkinter / matplotlib / numpy / vgamepad / pyserial / keyboard
      （详见 requirements.txt）
"""

import importlib.util
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
# pythonw 双击启动（bat）时没有控制台，sys.stdout/stderr 是 None ——
# 任何 print 都会 AttributeError。指到空设备，让 GUI 不依赖控制台。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import numpy as np


# ============================================================
#  中文字体 —— 不设置的话图里中文全是"方形框"
#  ------------------------------------------------------------
#  matplotlib 默认字体是 DejaVu Sans，它【没有任何中文字形】，
#  所以坐标轴/标题/图例里的中文会渲染成豆腐块（tkinter 控件用系统字体，
#  一般没这个问题，中招的通常是图）。按候选列表挑一个系统里真实存在的中文字体。
# ============================================================
CJK_FONT_CANDIDATES = (
    "Microsoft YaHei", "Microsoft YaHei UI", "SimHei", "SimSun", "DengXian",
    "KaiTi", "FangSong", "YouYuan", "STXihei", "STSong",
    "Noto Sans SC", "Noto Sans CJK SC", "Source Han Sans SC", "Source Han Sans CN",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "PingFang SC", "Heiti SC",
    "Arial Unicode MS",
)
_FONT_PICKED = None


def setup_matplotlib_font():
    """给 matplotlib 挑一个中文字体，返回字体名（没找到返回 None）"""
    global _FONT_PICKED
    picked = None
    try:
        have = {f.name for f in fontManager_names()}
        picked = next((c for c in CJK_FONT_CANDIDATES if c in have), None)
    except Exception:
        picked = None
    if picked:
        existing = [f for f in matplotlib.rcParams["font.sans-serif"] if f != picked]
        matplotlib.rcParams["font.family"] = "sans-serif"
        matplotlib.rcParams["font.sans-serif"] = [picked] + existing
        _FONT_PICKED = picked
    # 负号：有些字体缺 U+2212，会把负号也画成方块，用 ASCII 的 '-' 最保险
    matplotlib.rcParams["axes.unicode_minus"] = False
    return picked


def fontManager_names():
    from matplotlib import font_manager
    return font_manager.fontManager.ttflist


def ensure_cjk_font():
    """
    每次画图前再确认一遍字体设置还在。
    为什么要这么啰嗦：`font.sans-serif` 是全局 rcParams，万一被别处（别的库、
    交互式环境、reload）动过，中文就会立刻变回方块。这里只做一次"字符串比较"，
    开销可以忽略，但能保证画出来的永远是中文。
    """
    if not _FONT_PICKED:
        return None
    try:
        cur = matplotlib.rcParams["font.sans-serif"]
        if not cur or cur[0] != _FONT_PICKED:
            rest = [f for f in cur if f != _FONT_PICKED]
            matplotlib.rcParams["font.family"] = "sans-serif"
            matplotlib.rcParams["font.sans-serif"] = [_FONT_PICKED] + rest
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass
    return _FONT_PICKED


def setup_tk_font(root):
    """
    把 Tk 的默认字体也换成中文字体。
    中文 Windows 下通常本来就正常，但英文系统/精简系统可能缺字形，
    这里判断"系统里确实有这个字体"再换，换不到就不动。
    """
    try:
        import tkinter.font as tkfont
        families = set(tkfont.families(root))
        picked = next((c for c in CJK_FONT_CANDIDATES if c in families), None)
        if not picked:
            return None
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont",
                     "TkHeadingFont", "TkTooltipFont"):
            try:
                tkfont.nametofont(name).configure(family=picked)
            except Exception:
                pass
        return picked
    except Exception:
        return None


FONT_PICKED = setup_matplotlib_font()

try:
    import serial.tools.list_ports as _list_ports
except Exception:
    _list_ports = None


# ============================================================
#  路径 & 加载同目录的手柄映射器
# ============================================================
# 打包成 exe 时：
#   * 代码/资源被解到临时目录 sys._MEIPASS（只读）
#   * 配置文件要放在 exe 旁边（可写），否则改了存不下来
if getattr(sys, "frozen", False):
    SCRIPT_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", SCRIPT_DIR)
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = SCRIPT_DIR

BTN_MAP_PATH = os.path.join(SCRIPT_DIR, "btn_map.txt")
SPLINE_JSON_PATH = os.path.join(SCRIPT_DIR, "spline_curve.json")
FORCE_CURVE_JSON_PATH = os.path.join(SCRIPT_DIR, "force_curve.json")
FORCE_Y_MAX = 5.0        # 力量曲线纵坐标上限(A)：15A 根本到不了，画那么高浪费分辨率
ICON_FILE = os.path.join(SCRIPT_DIR, "steering-wheel.ico")
if not os.path.exists(ICON_FILE):                     # 兜底：assets/ 里也放了一份
    ICON_FILE = os.path.join(SCRIPT_DIR, "assets", "steering-wheel.ico")
MAPPER_FILE = os.path.join(RESOURCE_DIR, "gamepad_mapper.py")
if not os.path.exists(MAPPER_FILE):                 # 非打包时就是同目录
    MAPPER_FILE = os.path.join(SCRIPT_DIR, "gamepad_mapper.py")


def apply_window_icon(root):
    """
    给窗口设置方向盘图标。
    原版 CNC 的 GUI 只把 .ico 交给 PyInstaller 当 exe 图标，窗口本身还是 Tk 默认羽毛，
    这里补上 —— 失败也不影响使用（比如 Linux 下 .ico 支持不好）。
    """
    try:
        if os.path.exists(ICON_FILE):
            root.iconbitmap(default=ICON_FILE)
            return True
    except Exception:
        pass
    return False


def load_mapper():
    """
    按【文件路径】把 gamepad_mapper.py 当模块加载进来（别名 wheel_mapper）。
    这样文件保持中文名不影响使用，也不怕以后改名。
    """
    if not os.path.exists(MAPPER_FILE):
        return None, "找不到 %s" % MAPPER_FILE
    try:
        spec = importlib.util.spec_from_file_location("wheel_mapper", MAPPER_FILE)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["wheel_mapper"] = mod
        spec.loader.exec_module(mod)      # __name__ != "__main__"，所以不会跑 main()
        return mod, None
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)


_MAPPER, _MAPPER_ERR = load_mapper()
HAVE_MAPPER = _MAPPER is not None

# 用映射器里的算法/常量，保证 GUI 和手柄脚本行为完全一致
if HAVE_MAPPER:
    evaluate_catmull_rom = _MAPPER.evaluate_catmull_rom
    find_target_ports = _MAPPER.find_target_ports
    TARGET_PORT_KEYWORD = _MAPPER.TARGET_PORT_KEYWORD
    ESP_PARAM_NAMES = tuple(_MAPPER.ESP_PARAM_NAMES)
    LOCAL_CONFIG_KEYS = set(_MAPPER.LOCAL_CONFIG_KEYS)
    AXIS_NAMES = set(_MAPPER.AXIS_NAMES)
    _looks_like_bluetooth = _MAPPER._looks_like_bluetooth
else:                       # 兜底：映射器加载失败时 GUI 仍能看曲线/改配置
    TARGET_PORT_KEYWORD = "CH340"
    ESP_PARAM_NAMES = ()
    LOCAL_CONFIG_KEYS = set()
    AXIS_NAMES = set()

    def evaluate_catmull_rom(x, xs, ys):
        return 0.0

    def find_target_ports(keyword=TARGET_PORT_KEYWORD):
        return []


def catmull_rom_curve(control_xs, control_ys, n_points=300):
    """采样整条样条曲线，用于画图"""
    if len(control_xs) < 2:
        return [], []
    xs = np.linspace(control_xs[0], control_xs[-1], n_points)
    ys = [evaluate_catmull_rom(float(x), control_xs, control_ys) for x in xs]
    return xs, ys


def load_esp_defaults():
    """
    从 firmware/pinconfig.py 读出参数当前值，作为 GUI 滑条的默认值。

    为什么需要这个：btn_map.txt 里的小米参数默认是【注释掉】的，
    load_btn_map() 读不到它们。如果滑条默认取 min，那点一下"立即下发"
    就会把 K_SPRING / MAX_CURRENT 全推成 0 —— 方向盘直接没力，很危险。

    读不到就用下面 PARAM_DEFS 里写死的兜底值。
    返回 {key: float}
    """
    out = {}
    # 找 pinconfig.py：打包时在 exe 旁边找，开发时在上一级 firmware/ 找
    cands = [
        os.path.join(SCRIPT_DIR, "pinconfig.py"),
        os.path.join(os.path.dirname(SCRIPT_DIR), "firmware", "pinconfig.py"),
        os.path.join(SCRIPT_DIR, "..", "firmware", "pinconfig.py"),
    ]
    path = next((p for p in cands if os.path.exists(p)), None)
    if not path:
        return out
    try:
        import ast
        tree = ast.parse(open(path, "r", encoding="utf-8-sig").read())
        for n in tree.body:
            if isinstance(n, ast.Assign):
                name = getattr(n.targets[0], "id", None)
                if not name:
                    continue
                try:
                    v = ast.literal_eval(n.value)
                except Exception:
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[name] = float(v)
        print("  ✔ 已从 %s 读入 %d 个默认值"
              % (os.path.relpath(path, SCRIPT_DIR), len(out)))
    except Exception as e:
        print("  ⚠️ 读 pinconfig.py 失败（用内置兜底值）: %s" % e)
    return out


PARAM_DEFS = None       # 在 ParamPanel 里定义（见下）


# ============================================================
#  配置文件读写（utf-8-sig 免疫 BOM；保留注释，只改值）
# ============================================================
# 踏板归一化阈值（和映射器 normalize_pedal 一致）：raw ≤ MIN×1.1 → 0；raw ≥ MAX×0.9 → 1
PEDAL_LOW_MARGIN = 0.10
PEDAL_HIGH_MARGIN = 0.10
# PC 端原始值低通：用户要求【先不加滤波】→ α=1.0 直通（原始值原样用）。
# 想开滤波就改回 0.35（50Hz 下 ≈0.1s 收敛）。
PEDAL_RAW_EMA = 1.0


def pedal_ema(prev, new, alpha=PEDAL_RAW_EMA):
    """指数滑动平均；prev=None 表示第一帧，原样采用"""
    return float(new) if prev is None else prev + alpha * (float(new) - prev)


def pedal_cal_values():
    """btn_map.txt 里的踏板标定 -> (oil_min, oil_max, brake_min, brake_max, oil_inv, brake_inv)"""
    cfg = load_btn_map()

    def _f(key):
        v = cfg.get(key)
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    def _inv(key):
        return str(cfg.get(key, "0")).lower() in ("1", "true", "yes")

    return (_f("PEDAL_OIL_MIN_RAW"), _f("PEDAL_OIL_MAX_RAW"),
            _f("PEDAL_BRAKE_MIN_RAW"), _f("PEDAL_BRAKE_MAX_RAW"),
            _inv("PEDAL_OIL_INVERT"), _inv("PEDAL_BRAKE_INVERT"))


def pedal_norm(raw, lo, hi, invert=0):
    if raw is None or lo is None or hi is None or hi == lo:
        return 0.0
    r = float(raw)
    lo = float(lo)
    hi = float(hi)
    if invert:
        r = lo + hi - r
    z0 = lo * (1.0 + PEDAL_LOW_MARGIN)
    f0 = hi * (1.0 - PEDAL_HIGH_MARGIN)
    if r <= z0:
        return 0.0
    if r >= f0:
        return 1.0
    if f0 <= z0:
        return 0.0
    return (r - z0) / (f0 - z0)


def load_btn_map():
    """读 btn_map.txt -> {key: value_str}（忽略注释行）"""
    cfg = {}
    if not os.path.exists(BTN_MAP_PATH):
        return cfg
    with open(BTN_MAP_PATH, "r", encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, _, v = s.partition("=")
            k, v = k.strip(), v.strip()
            if k and v:
                cfg[k] = v
    return cfg


def save_btn_map(cfg):
    """
    把 cfg 里的键写回 btn_map.txt：
      * 已存在的行 -> 只改值（保留注释、顺序、大小写）
      * 不存在的键 -> 追加到文件末尾（小米电机参数是新增的，走这条路）
      * 绝不删除任何东西
      * 一律用 utf-8-sig（带 BOM）写：中文 Windows 的记事本靠 BOM 认 UTF-8，
        没有 BOM 会按 GBK 显示成乱码；读取端 load_btn_map/load_config 用 utf-8-sig 自动吃 BOM
    """
    if not os.path.exists(BTN_MAP_PATH):
        with open(BTN_MAP_PATH, "w", encoding="utf-8-sig") as f:
            f.write("# btn_map.txt — 由 config_gui.py 生成\n")
            for k in sorted(cfg):
                f.write("%s = %s\n" % (k, cfg[k]))
        return

    with open(BTN_MAP_PATH, "r", encoding="utf-8-sig") as f:
        lines = f.readlines()

    updated = set()
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, _, _v = s.partition("=")
        k = k.strip()
        if k in cfg:
            lines[i] = "%s = %s\n" % (k, cfg[k])
            updated.add(k)

    missing = [k for k in cfg if k not in updated]
    if missing:
        lines.append("\n# ---- 由 GUI 写入的小米电机参数（会通过 <CFG,...> 下发给 ESP32）----\n")
        for k in sorted(missing):
            lines.append("%s = %s\n" % (k, cfg[k]))

    with open(BTN_MAP_PATH, "w", encoding="utf-8-sig") as f:
        f.writelines(lines)


def load_spline_json():
    """读样条控制点，返回 ([xs], [ys]) 或 (None, None)"""
    if not os.path.exists(SPLINE_JSON_PATH):
        return None, None
    try:
        with open(SPLINE_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        pts = data.get("control_points", [])
        if len(pts) >= 2:
            return [float(p[0]) for p in pts], [float(p[1]) for p in pts]
    except (json.JSONDecodeError, KeyError, ValueError, OSError):
        pass
    return None, None


def save_spline_json(xs, ys, angle_max):
    pts = [[round(xs[i], 2), round(ys[i], 4)] for i in range(len(xs))]
    with open(SPLINE_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"angle_max": angle_max, "control_points": pts},
                  f, indent=2, ensure_ascii=False)


def load_force_json():
    """力量曲线控制点 -> ([角度], [力A]) 或 (None, None)"""
    if not os.path.exists(FORCE_CURVE_JSON_PATH):
        return None, None
    try:
        with open(FORCE_CURVE_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        pts = data.get("force_points", [])
        if len(pts) >= 2:
            return [float(p[0]) for p in pts], [float(p[1]) for p in pts]
    except (json.JSONDecodeError, KeyError, ValueError, OSError):
        pass
    return None, None


def save_force_json(xs, ys):
    pts = [[round(xs[i], 2), round(ys[i], 4)] for i in range(len(xs))]
    with open(FORCE_CURVE_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"force_points": pts}, f, indent=2, ensure_ascii=False)


# ============================================================
#  SliderRow — 滑条 + 数值框（移植）
# ============================================================
class SliderRow(ttk.Frame):
    def __init__(self, parent, label, min_val, max_val, default,
                 decimals=2, step=None, on_change=None):
        super().__init__(parent)
        self.min_val = float(min_val)
        self.max_val = float(max_val)
        self.decimals = int(decimals)
        self.step = step if step else (10 ** -self.decimals)
        self.on_change = on_change
        self._suppress = False

        ttk.Label(self, text=label, width=22, anchor="w").pack(side=tk.LEFT)
        self.var = tk.DoubleVar(value=float(default))
        self.scale = ttk.Scale(self, from_=self.min_val, to=self.max_val,
                               orient=tk.HORIZONTAL, variable=self.var,
                               command=self._on_slider_change)
        self.scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3)
        self.entry_var = tk.StringVar(value=self._fmt(float(default)))
        self.entry = ttk.Entry(self, textvariable=self.entry_var, width=8)
        self.entry.pack(side=tk.LEFT)
        self.entry.bind("<Return>", self._on_entry_change)
        self.entry.bind("<FocusOut>", self._on_entry_change)

    def _fmt(self, val):
        return ("%." + str(self.decimals) + "f") % float(val)

    def _on_slider_change(self, event=None):
        if self._suppress:
            return
        v = self.var.get()
        self._suppress = True
        self.entry_var.set(self._fmt(v))
        self._suppress = False
        if self.on_change:
            self.on_change(v)

    def _on_entry_change(self, event=None):
        if self._suppress:
            return
        try:
            v = float(self.entry_var.get())
        except ValueError:
            self.entry_var.set(self._fmt(self.var.get()))
            return
        v = max(self.min_val, min(self.max_val, v))
        self._suppress = True
        self.var.set(v)
        self.entry_var.set(self._fmt(v))
        self._suppress = False
        if self.on_change:
            self.on_change(v)

    def get(self):
        return float(self.var.get())

    def set(self, val):
        try:
            v = float(val)
        except (TypeError, ValueError):
            return
        v = max(self.min_val, min(self.max_val, v))
        self._suppress = True
        self.var.set(v)
        self.entry_var.set(self._fmt(v))
        self._suppress = False


# ============================================================
#  样条曲线编辑面板（移植 + 实时角度光标）
# ============================================================
class SplineEditorPanel(ttk.Frame):
    def __init__(self, parent, angle_max=110, on_spline_change=None):
        super().__init__(parent)
        self.angle_max = float(angle_max)
        self.on_spline_change = on_spline_change
        self.control_xs = []
        self.control_ys = []
        self.drag_idx = None
        self.hover_idx = None
        self._cur_angle_deg = None
        self._cur_angle_norm = None
        self._dead_zone = 1.0

        xs, ys = load_spline_json()
        if xs and len(xs) >= 2:
            self.control_xs, self.control_ys = xs, ys
        else:
            self._init_defaults()

        self.figure = Figure(figsize=(6.2, 3.3), dpi=100)   # 压矮一点：别把下面的遥测行挤出窗口
        self.ax = self.figure.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._last_marker_t = 0.0
        self._draw()

    def _init_defaults(self):
        a = self.angle_max
        self.control_xs = [0.0, a * 0.25, a * 0.5, a * 0.75, a]
        self.control_ys = [0.0, 0.45, 0.7, 0.88, 1.0]

    def set_angle_max(self, new_max):
        self.angle_max = float(new_max)
        self.control_xs[0] = 0.0
        self.control_xs[-1] = self.angle_max
        self._draw()
        self._notify_change()

    def get_spline_data(self):
        return list(self.control_xs), list(self.control_ys)

    def set_current_angle(self, angle_deg, angle_norm):
        self._cur_angle_deg = angle_deg
        self._cur_angle_norm = angle_norm
        # 角度标记最多每 120ms 重画一次：matplotlib 全图重画很贵，
        # 以前 15Hz 每帧都画，转方向盘时 GUI 卡成幻灯片
        now = time.monotonic()
        if now - self._last_marker_t < 0.12:
            return
        self._last_marker_t = now
        self._draw()

    def clear_angle(self):
        had = self._cur_angle_deg is not None
        self._cur_angle_deg = None
        self._cur_angle_norm = None
        if had:
            self._draw()        # 断开后只重画一次清掉标记，别每帧都画

    def set_thresholds(self, dead_zone):
        """死区竖线（小米电机没有三段 PID，只有 DEAD_ZONE_DEG）"""
        try:
            self._dead_zone = float(dead_zone)
        except (TypeError, ValueError):
            self._dead_zone = 1.0
        self._draw()

    def _draw(self):
        ensure_cjk_font()      # 画之前再确认一次中文字体（被别处改过也不会变方块）
        self.ax.clear()
        if len(self.control_xs) < 2:
            self.canvas.draw_idle()
            return
        cx, cy = catmull_rom_curve(self.control_xs, self.control_ys)
        self.ax.plot(cx, cy, "-", color="#1f77b4", lw=2, label="转向曲线")
        self.ax.plot(self.control_xs, self.control_ys, "o", color="#d62728",
                     ms=7, label="控制点")
        # 线性参考
        self.ax.plot([0, self.angle_max], [0, 1.0], "--", color="#bbbbbb",
                     lw=1, label="线性参考")
        # 死区带
        if self._dead_zone > 0:
            self.ax.axvspan(0, self._dead_zone, color="#ffe08a", alpha=0.5)
        # 当前角度光标
        if self._cur_angle_deg is not None:
            self.ax.axvline(abs(self._cur_angle_deg), color="#2ca02c",
                            lw=1.2, alpha=0.8)
            if self._cur_angle_norm is not None:
                self.ax.plot([abs(self._cur_angle_deg)], [abs(self._cur_angle_norm)],
                             "o", color="#2ca02c", ms=9)
        self.ax.set_xlim(-2, self.angle_max + 2)
        self.ax.set_ylim(-0.05, 1.08)
        self.ax.set_xlabel("方向盘角度 (°)  —— 左右对称")
        self.ax.set_ylabel("手柄输出 (-1 ~ 1)")
        self.ax.grid(True, alpha=0.3)
        self.ax.legend(loc="lower right", fontsize=8)
        self.ax.set_title("转向灵敏度曲线（拖动红点改；右键删点；空白处右键加点）",
                          fontsize=9)
        self.canvas.draw_idle()

    def _find_point(self, mx, my):
        if not self.control_xs:
            return None
        px = np.array(self.control_xs)
        py = np.array(self.control_ys)
        d2 = (px - mx) ** 2 + ((py - my) / max(0.01, self.ax.get_ylim()[1])) ** 2
        i = int(np.argmin(d2))
        if abs(px[i] - mx) < self.angle_max * 0.06 and abs(py[i] - my) < 0.12:
            return i
        return None

    def _on_press(self, event):
        if event.inaxes is not self.ax or event.xdata is None:
            return
        idx = self._find_point(event.xdata, event.ydata)
        if event.button == 3:               # 右键：加点 / 删点
            if idx is not None:
                self._remove_point(idx)
            else:
                self._add_point(event.xdata)
            return
        self.drag_idx = idx

    def _on_release(self, event):
        if self.drag_idx is not None:
            self.drag_idx = None
            self._notify_change()

    def _on_motion(self, event):
        if self.drag_idx is None or event.inaxes is not self.ax or event.xdata is None:
            return
        self._move_point(self.drag_idx, event.xdata, event.ydata)

    def _move_point(self, idx, nx, ny):
        lo = self.control_xs[idx - 1] + 1.0 if idx > 0 else 0.0
        hi = self.control_xs[idx + 1] - 1.0 if idx < len(self.control_xs) - 1 else self.angle_max
        nx = max(lo, min(hi, nx))
        self.control_xs[idx] = round(nx, 2)
        self.control_ys[idx] = round(max(0.0, min(1.0, ny)), 4)
        self._draw()

    def _add_point(self, nx):
        if not (0 < nx < self.angle_max):
            return
        for i in range(1, len(self.control_xs)):
            if self.control_xs[i] > nx:
                ny = evaluate_catmull_rom(nx, self.control_xs, self.control_ys)
                self.control_xs.insert(i, round(nx, 2))
                self.control_ys.insert(i, round(ny, 4))
                self._draw()
                self._notify_change()
                return

    def _remove_point(self, idx):
        if len(self.control_xs) <= 3:
            messagebox.showinfo("提示", "至少保留 3 个控制点")
            return
        if idx in (0, len(self.control_xs) - 1):
            messagebox.showinfo("提示", "首尾控制点不能删（0° 和最大角度）")
            return
        del self.control_xs[idx]
        del self.control_ys[idx]
        self._draw()
        self._notify_change()

    def _notify_change(self):
        if self.on_spline_change:
            self.on_spline_change()

    def reset_to_linear(self):
        self._init_defaults()
        self._draw()
        self._notify_change()


# ============================================================
#  参数面板（小米电机参数）
# ============================================================
class ParamPanel(ttk.Frame):

    # 键名必须和 ESP32 端 main.py 的 apply_pc_cfg 白名单一致；
    # 本地项必须和 gamepad_mapper.py 的 LOCAL_CONFIG_KEYS 一致。
    # 格式: (键, 标签, 最小, 最大, 小数位, 默认值)
    #   ★ 默认值优先级：btn_map.txt 里写了的 > firmware/pinconfig.py 的当前值 > 这里的兜底
    #     绝不能默认到最小值 —— 那样点"立即下发"会把力量清零！
    PARAM_DEFS = {
        "转向（PC 端本地）": [
            ("zero_angle_range", "死区 (°)", 0.0, 20.0, 1, 0.0),
            ("angle_max", "最大转角 (°)", 30.0, 200.0, 0, 110.0),
            ("angle_sensitivity", "灵敏度 ×", 0.1, 5.0, 2, 1.0),
            ("angle_invert", "方向反向 (0/1)", 0.0, 1.0, 0, 0.0),
        ],
        "踏板（PC 端本地）": [
            ("foot_min", "Foot Min", 0.0, 1.0, 2, 0.0),
            ("foot_max", "Foot Max", 0.0, 1.0, 2, 1.0),
            ("shoulder_threshold", "肩键阈值", 0.0, 1.0, 2, 0.1),
        ],
        "震动回传（PC 端本地）": [
            ("vib_send_interval", "发送间隔 (s)", 0.001, 0.1, 3, 0.01),
            ("vib_intensity", "强度系数(≤1 减弱)", 0.1, 1.0, 2, 1.0),
        ],
        "★ 弹簧阻尼（下发 ESP32）": [
            ("K_SPRING", "K_SPRING (A/度)", 0.0, 0.30, 4, 0.05),
            ("K_DAMPER", "K_DAMPER (A/度·秒)", 0.0, 0.02, 5, 0.0022),
            ("K_INT", "K_INT", 0.0, 0.05, 4, 0.0),
            ("INT_LIMIT", "INT_LIMIT", 0.0, 1000.0, 0, 200.0),
        ],
        "★ 限幅 / 滤波（下发 ESP32）": [
            ("MAX_CURRENT", "MAX_CURRENT (A)", 0.1, 20.0, 2, 5.0),
            ("DEAD_ZONE_DEG", "DEAD_ZONE_DEG (°)", 0.0, 10.0, 2, 1.0),
            ("EMA_ALPHA", "EMA_ALPHA", 0.05, 1.0, 2, 0.5),
            ("FRICTION_COMP", "FRICTION_COMP (A)", 0.0, 1.0, 3, 0.0),
        ],
        "★ 安全 / 震动 / 方向（下发 ESP32）": [
            ("MAX_WHEEL_SPEED_DPS", "转速上限 (°/s)", 0.0, 3000.0, 0, 600.0),
            ("SPEED_DAMP_GAIN", "超速阻尼增益", 0.0, 0.1, 4, 0.01),
            ("DIR_SIGN", "DIR_SIGN (+1/-1)", -1.0, 1.0, 0, 1.0),
        ],
        # 震动：游戏把振动给虚拟手柄，PC 转发给 ESP32，电机就"突然往一侧发力"。
        # kick 模式下 VIB_FORCE 才是真正决定力度的量（VIB_GAIN 是 offset 模式的老参数）。
        "★ 震动（下发 ESP32）": [
            ("VIB_FORCE", "VIB_FORCE 力度 (A)", 0.0, 5.0, 2, 1.2),
            ("VIB_THRESHOLD", "VIB_THRESHOLD 门槛", 0.0, 0.9, 2, 0.05),
            ("VIB_SIGN", "VIB_SIGN 方向 (+1/-1)", -1.0, 1.0, 0, 1.0),
            ("VIB_GAIN", "VIB_GAIN (A) [offset模式]", 0.0, 10.0, 2, 1.5),
            ("VIB_MAX", "VIB_MAX (A) [offset模式]", 0.0, 10.0, 2, 2.0),
        ],
        "★ 目标角度（下发 ESP32）": [
            ("TARGET_ANGLE_DEG", "TARGET_ANGLE_DEG (°)", -180.0, 180.0, 1, 0.0),
        ],
    }

    # 踏板标定值（PEDAL_*）不再随 <CFG> 下发 —— ESP32 只回传原始值，
    # 归一化在 PC 端用 btn_map.txt 里的标定值算（见 gamepad_mapper.py 的 normalize_pedal）。

    def __init__(self, parent, on_param_change=None, on_angle_max_change=None,
                 on_deadzone_change=None, on_push_request=None):
        super().__init__(parent)
        self.on_param_change = on_param_change
        self.on_angle_max_change = on_angle_max_change
        self.on_deadzone_change = on_deadzone_change
        self.on_push_request = on_push_request
        self.sliders = {}
        self._values = load_btn_map()
        # ESP32 上 pinconfig.py 的当前值（作为默认，避免默认到最小值）
        self._esp_defaults = load_esp_defaults()

        canvas = tk.Canvas(self, width=392, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=canvas.yview)
        self.scroll_frame = ttk.Frame(canvas)
        self.scroll_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.bind("<MouseWheel>",
                    lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        self._port_var = tk.StringVar()
        self._baud_var = tk.StringVar(value=self._values.get("baudrate", "115200"))
        self._combo = None
        self._build()

    # ---------- 构建界面 ----------
    def _build(self):
        port_frame = ttk.LabelFrame(self.scroll_frame, text=" 串口 ", padding=6)
        port_frame.pack(fill=tk.X, padx=4, pady=3)
        row = ttk.Frame(port_frame)
        row.pack(fill=tk.X)
        ttk.Label(row, text="COM:", width=5).pack(side=tk.LEFT)
        self._combo = ttk.Combobox(row, textvariable=self._port_var,
                                   state="readonly", width=22)
        self._combo.pack(side=tk.LEFT, padx=3)
        self._combo.bind("<<ComboboxSelected>>", self._on_port_change)
        self._combo.bind("<Button-1>", lambda e: self._refresh_ports())
        ttk.Button(row, text="↻", width=3, command=self._refresh_ports).pack(side=tk.LEFT)
        row2 = ttk.Frame(port_frame)
        row2.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(row2, text="Baud:", width=5).pack(side=tk.LEFT)
        baud = ttk.Combobox(row2, textvariable=self._baud_var, state="readonly", width=10,
                            values=["9600", "19200", "38400", "57600", "115200",
                                    "230400", "460800", "921600"])
        baud.pack(side=tk.LEFT, padx=3)
        baud.bind("<<ComboboxSelected>>", self._on_baud_change)
        ttk.Label(row2, text="  脚本里的 UART_BAUD 要一致", foreground="gray").pack(side=tk.LEFT)

        # 下拉框的选项列表自己留一份 Python 列表：
        # ttk.Combobox["values"] 回读出来可能是 str 也可能是 tuple（跟 Tk 版本有关），
        # 直接索引取值不可靠 —— 所以不复用它。
        self._ports = ["AUTO"]

        for group, params in self.PARAM_DEFS.items():
            lf = ttk.LabelFrame(self.scroll_frame, text=" " + group + " ", padding=6)
            lf.pack(fill=tk.X, padx=4, pady=3)
            for key, label, vmin, vmax, dec, fallback in params:
                # 默认值优先级：btn_map.txt 里写了 > pinconfig.py 的当前值 > 兜底
                # 绝不默认到 min —— 否则"立即下发"会把力量清零
                raw = self._values.get(key, self._esp_defaults.get(key, fallback))
                try:
                    default = float(raw)
                except (TypeError, ValueError):
                    default = float(fallback)
                default = max(vmin, min(vmax, default))
                sr = SliderRow(lf, label=label, min_val=vmin, max_val=vmax,
                               default=default, decimals=dec,
                               on_change=lambda val, k=key: self._on_slider(k, val))
                sr.pack(fill=tk.X, padx=2, pady=1)
                self.sliders[key] = sr

        # 最后再填串口下拉（必须在 _combo 建好之后）
        self._refresh_ports()

    def _refresh_ports(self):
        """扫描串口：名字含 CH340 的排前面，蓝牙跳过"""
        ports, labels = [], []
        if _list_ports is not None:
            try:
                hit = [d for d, _ in (find_target_ports() if HAVE_MAPPER else [])]
                for p in _list_ports.comports():
                    if HAVE_MAPPER and _looks_like_bluetooth(p):
                        continue
                    ports.append(p.device)
                    tag = " ★CH340" if p.device in hit else ""
                    labels.append("%s  %s%s" % (p.device, (p.description or "?")[:34], tag))
            except Exception:
                pass
        self._ports = ["AUTO"] + ports
        labels = ["AUTO  (自动扫描 CH340)"] + labels
        self._combo["values"] = labels
        cur = str(self._values.get("port", "AUTO"))
        idx = 0
        for i, dev in enumerate(self._ports):
            if dev.upper() == cur.upper():
                idx = i
                break
        if 0 <= idx < len(self._ports):
            self._combo.current(idx)
        return self._ports

    def _selected_port(self):
        """把下拉框选项映射回端口名。用自己维护的 self._ports，不读控件"""
        i = self._combo.current()
        if not hasattr(self, "_ports") or not self._ports:
            return "AUTO"
        if i < 0 or i >= len(self._ports):
            return "AUTO"
        return self._ports[i]

    def _on_port_change(self, event=None):
        self._values["port"] = self._selected_port()
        save_btn_map({"port": self._selected_port()})
        if self.on_param_change:
            self.on_param_change()

    def _on_baud_change(self, event=None):
        self._values["baudrate"] = self._baud_var.get()
        save_btn_map({"baudrate": self._baud_var.get()})
        if self.on_param_change:
            self.on_param_change()

    def _on_slider(self, key, val):
        # 整数型参数就存整数，免得 btn_map.txt 里出现 "1.0"
        if key in ("angle_max", "angle_invert", "INT_LIMIT", "MAX_WHEEL_SPEED_DPS",
                   "DIR_SIGN"):
            text = "%d" % int(round(val))
        else:
            text = ("%g" % float(val))
        self._values[key] = text
        save_btn_map({key: text})
        if key == "angle_max" and self.on_angle_max_change:
            self.on_angle_max_change(val)
        if key == "DEAD_ZONE_DEG" and self.on_deadzone_change:
            self.on_deadzone_change(val)
        # 改的是要下发给 ESP32 的参数 -> 请求立即下发
        if key in ESP_PARAM_NAMES and self.on_push_request:
            self.on_push_request()
        if self.on_param_change:
            self.on_param_change()

    def get_all_values(self):
        return {k: sr.get() for k, sr in self.sliders.items()}

    def get_esp_params(self):
        """只取要下发给 ESP32 的那些（键名在 ESP 白名单里）"""
        if not ESP_PARAM_NAMES:
            return {}
        return {k: sr.get() for k, sr in self.sliders.items() if k in ESP_PARAM_NAMES}

    def set_values(self, values_dict):
        for k, v in values_dict.items():
            if k in self.sliders:
                self.sliders[k].set(v)


# ============================================================
#  🎯 踏板标定向导
#  ------------------------------------------------------------
#  为什么标定放在 PC 端做（而不是 ESP32 自己上电采）：
#    1. "一步步提示用户该干什么"这件事只有在有界面的地方才做得了；
#       原来那套是靠方向盘上的按键组合进流程，用户根本看不到现在该干嘛。
#    2. ESP32 那边内存实在不够：那套代码 719 语句（常驻约 25KB、编译峰值 70KB+），
#       而这块 WROOM 的 MicroPython 堆只有 ~100KB，其它模块已经贴着天花板了。
#
#  分工：
#    ESP32：读 ADC → 把【原始值】随遥测帧发上来（第 7、8 个字段）→ 接收算好的标定值
#    PC   ：本向导按提示采两段数据 → 算出去两端离群点的平均值 → 下发 + 存档
#
#  "原始值"是什么：踏板的 ADC 读数 0~65535（read_u16），没经过任何标定。
#  松开时是一个数、踩到底时是另一个数，每个踏板都不一样，所以必须实测。
# ============================================================

PEDAL_CAL_SAMPLES = 100        # 每段采多少条
PEDAL_CAL_INTERVAL_MS = 50     # 采样间隔（50ms = 20Hz，100 条约 5 秒）
PEDAL_CAL_TRIM = 0.10          # 去掉两端各 10% 的离群点再平均
PEDAL_CAL_MIN_SPAN = 1200      # 松开与踩下的差值小于它就算标定失败（踏板没接/没踩到底）


def trim_mean(vals, trim=PEDAL_CAL_TRIM):
    """
    去掉两端各 trim 比例的离群点，再取平均。返回 (平均值, 用了几条)。
    和 ESP32 那边原来的算法一致 —— 平均一个数没什么玄机，
    关键是"先去离群点"，因为 ADC 偶尔会蹦一个离谱的值，直接平均会被它带偏。
    """
    n = len(vals)
    if n == 0:
        return None, 0
    s = sorted(vals)
    k = int(n * float(trim))
    if n - 2 * k < 1:
        k = 0
    part = s[k:n - k] if k else s
    return sum(part) / float(len(part)), len(part)


class PedalCalWizard(object):
    """
    踏板标定向导窗口。用法：
        PedalCalWizard(parent_gui)      # 自己弹窗，跟着提示点就行
    需要的接口（都由 SteeringConfigGUI 提供）：
        telemetry()  -> 返回一包遥测 dict（含 oil_raw / brake_raw）
        send_frame() -> 把一帧 <CFG,...> 发给 ESP32
        save_cfg()   -> 把若干键值写进 btn_map.txt（持久保存）
    """

    def __init__(self, gui):
        self.gui = gui
        self.win = tk.Toplevel(gui.root)
        self.win.title("🎯 踏板标定")
        self.win.transient(gui.root)
        self.win.resizable(False, False)

        self.samples = []              # 本段采到的 (oil_raw, brake_raw)
        self.phase = "released"        # released / pressed / done
        self.rel = None                # 第一段结果 (oil, brake)
        self.prs = None                # 第二段结果
        self._job = None               # after 定时器
        self._live = []                # 最近几次读数，给"实时值"显示用
        self.trim = PEDAL_CAL_TRIM
        self.n_samples = PEDAL_CAL_SAMPLES

        self._build()
        self._tick()

    # ---------------- 界面 ----------------
    def _build(self):
        pad = {"padx": 12, "pady": 4}
        top = ttk.Frame(self.win)
        top.pack(fill=tk.X, **pad)

        self.title_lbl = ttk.Label(top, text="第 1 步 / 共 3 步", font=("", 10, "bold"))
        self.title_lbl.pack(anchor=tk.W)
        self.hint = ttk.Label(top, text="", wraplength=520, justify=tk.LEFT)
        self.hint.pack(anchor=tk.W, pady=(6, 0))

        # 实时数值
        live = ttk.LabelFrame(self.win, text="实时原始值（0~65535，未标定）")
        live.pack(fill=tk.X, **pad)
        self.live_oil = ttk.Label(live, text="油门: --", font=("Consolas", 11))
        self.live_oil.pack(side=tk.LEFT, padx=10, pady=6)
        self.live_brk = ttk.Label(live, text="刹车: --", font=("Consolas", 11))
        self.live_brk.pack(side=tk.LEFT, padx=10, pady=6)
        self.state_lbl = ttk.Label(live, text="", foreground="gray")
        self.state_lbl.pack(side=tk.RIGHT, padx=10)

        self.pbar = ttk.Progressbar(self.win, length=520, maximum=self.n_samples)
        self.pbar.pack(**pad)
        self.prog_lbl = ttk.Label(self.win, text="")
        self.prog_lbl.pack(anchor=tk.W, padx=12)

        # 结果区（第 3 步才显示）
        self.res_box = ttk.LabelFrame(self.win, text="标定结果")
        self.res_lbl = ttk.Label(self.res_box, text="", justify=tk.LEFT,
                                 font=("Consolas", 10))
        self.res_lbl.pack(anchor=tk.W, padx=10, pady=6)

        # 按钮
        btns = ttk.Frame(self.win)
        btns.pack(fill=tk.X, **pad)
        self.btn_start = ttk.Button(btns, text="▶ 开始采集", command=self._start_phase)
        self.btn_start.pack(side=tk.LEFT, padx=2)
        self.btn_again = ttk.Button(btns, text="↻ 重来", command=self._restart)
        self.btn_again.pack(side=tk.LEFT, padx=2)
        self.btn_apply = ttk.Button(btns, text="✅ 下发并保存", command=self._apply)
        self.btn_apply.pack(side=tk.LEFT, padx=2)
        self.btn_close = ttk.Button(btns, text="关闭", command=self._close)
        self.btn_close.pack(side=tk.RIGHT, padx=2)

        self.win.protocol("WM_DELETE_WINDOW", self._close)
        self._show_step()

    def _show_step(self):
        """按当前阶段刷新界面文案和按钮可用状态"""
        if self.phase == "released":
            self.title_lbl.config(text="第 1 步 / 共 3 步：松开踏板")
            self.hint.config(
                text="请把两只脚【完全离开】油门和刹车踏板，然后点【开始采集】。\n"
                     "（这一段采的是【没踩的时候是多少】，所以千万别碰踏板）")
            self.btn_start.config(text="▶ 开始采集（松开状态下）", state=tk.NORMAL)
            self.btn_apply.config(state=tk.DISABLED)
            self.res_box.pack_forget()
        elif self.phase == "pressed":
            self.title_lbl.config(text="第 2 步 / 共 3 步：踩到底")
            self.hint.config(
                text="请把油门和刹车【两个都踩到底并保持住】，然后点【开始采集】。\n"
                     "（采的时候脚不要松，松了这一段会作废）")
            self.btn_start.config(text="▶ 开始采集（踩到底状态下）", state=tk.NORMAL)
            self.btn_apply.config(state=tk.DISABLED)
            self.res_box.pack_forget()
        else:
            self.title_lbl.config(text="第 3 步 / 共 3 步：完成")
            self.hint.config(text="标定算好了。点【下发并保存】就立刻生效，并写进 "
                                  "btn_map.txt（下次启动自动带上）。")
            self.btn_start.config(state=tk.DISABLED)
            self.btn_apply.config(state=tk.NORMAL)
            self.res_box.pack(fill=tk.X, padx=12, pady=4)

    # ---------------- 实时显示 ----------------
    def _tick(self):
        tele = self.gui.telemetry()
        oil_raw = tele.get("oil_raw") if tele else None
        brk_raw = tele.get("brake_raw") if tele else None
        if oil_raw is None or brk_raw is None:
            self.live_oil.config(text="油门: --")
            self.live_brk.config(text="刹车: --")
            self.state_lbl.config(
                text=("串口没通 / 固件太旧（帧里没有原始值）" if not tele or not tele.get("online")
                      else "等原始值…"), foreground="#c00")
        else:
            self.live_oil.config(text="油门: %4d" % oil_raw)
            self.live_brk.config(text="刹车: %4d" % brk_raw)
            # 判断"现在能不能开始采"：用两路原始值的差距当粗略参考
            self._live.append((oil_raw, brk_raw))
            if len(self._live) > 20:
                self._live.pop(0)
            if self.phase == "released":
                self.state_lbl.config(text="看起来是松开的" if
                                      self._stable(True) else "…还在动",
                                      foreground="gray")
            elif self.phase == "pressed":
                self.state_lbl.config(text="看起来踩下去了" if
                                      self._stable(False) else "…还在动",
                                      foreground="gray")
        if self._job is None:
            self._job = self.win.after(100, self._tick)

    def _stable(self, want_released):
        """最近几次读数是不是稳定（不看绝对值，只看"抖不抖"）"""
        if len(self._live) < 6:
            return False
        for i in range(2):
            vals = [v[i] for v in self._live[-6:]]
            if max(vals) - min(vals) > 60:      # 抖动超过 60 counts 就算没稳定
                return False
        return True

    # ---------------- 采样 ----------------
    def _start_phase(self):
        tele = self.gui.telemetry()
        if not tele or tele.get("oil_raw") is None:
            messagebox.showwarning(
                "收不到原始值",
                "现在从串口拿不到踏板的原始 ADC 值，没法标定。\n\n"
                "排查：\n"
                "  1. ESP32 那边要【新版固件】（遥测帧第 7、8 个字段是原始值），"
                "重新上传 main.py 和 uart_link.py\n"
                "  2. 串口要通（工具栏点【▶ 启动 Gamepad】，或用【📤 立即下发】那种临时连接）\n"
                "  3. 踏板要接在 ESP32 上（PEDAL_ENABLE=1）", parent=self.win)
            return
        self.samples = []
        self.pbar.config(value=0)
        self.btn_start.config(state=tk.DISABLED)
        self.prog_lbl.config(text="采集中… 0/%d" % self.n_samples)
        self._collect()

    def _collect(self):
        tele = self.gui.telemetry()
        oil_raw = tele.get("oil_raw") if tele else None
        brk_raw = tele.get("brake_raw") if tele else None
        if oil_raw is not None and brk_raw is not None:
            self.samples.append((oil_raw, brk_raw))
            self.pbar.config(value=len(self.samples))
            self.prog_lbl.config(text="采集中… %d/%d" % (len(self.samples), self.n_samples))
        if len(self.samples) >= self.n_samples:
            self._finish_phase()
            return
        self.win.after(PEDAL_CAL_INTERVAL_MS, self._collect)

    def _finish_phase(self):
        oil = [s[0] for s in self.samples]
        brk = [s[1] for s in self.samples]
        oil_avg, oil_n = trim_mean(oil, self.trim)
        brk_avg, brk_n = trim_mean(brk, self.trim)
        self.prog_lbl.config(
            text="采完 %d 条（去掉两端各 %.0f%% 离群点后用了 %d 条）："
                 "油门 %.1f，刹车 %.1f" % (len(self.samples), self.trim * 100, oil_n,
                                        oil_avg, brk_avg))
        if self.phase == "released":
            self.rel = (oil_avg, brk_avg)
            self.phase = "pressed"
            self._show_step()
            self.gui._log("踏板标定：第1段(松开)采完 %d 条 → 油门 %.1f 刹车 %.1f"
                          % (len(self.samples), oil_avg, brk_avg))
            # 顺便把"看起来对不对"提示一下：松开值一般比较小
            if oil_avg > 3000 or brk_avg > 3000:
                self.prog_lbl.config(
                    text=self.prog_lbl.cget("text") +
                    "\n⚠️ 松开值偏大（%.0f/%.0f）—— 是不是踩着了？或者踏板是反向的"
                    % (oil_avg, brk_avg))
                self.gui._log("⚠️ 踏板标定：松开值偏大（%.0f/%.0f），确认脚离开了踏板"
                              % (oil_avg, brk_avg))
        else:
            self.prs = (oil_avg, brk_avg)
            self.phase = "done"
            self._show_result()
            self._show_step()
            self.gui._log("踏板标定：第2段(踩到底)采完 %d 条 → 油门 %.1f 刹车 %.1f"
                          % (len(self.samples), oil_avg, brk_avg))

    # ---------------- 结果 ----------------
    def _build_result(self):
        """
        算出要下发的 4 个值。返回 (cfg_dict, 警告列表)。
        注意：raw_min/raw_max 是【大值在前还是小值在前】要排好序 ——
        ESP32 那边是 (raw - min) / (max - min)，如果 min > max 会算出负数直接被丢掉。
        所以这里统一发"小值给 MIN、大值给 MAX"，方向交给 PEDAL_*_INVERT 管。
        """
        (ro, rb) = self.rel
        (po, pb) = self.prs
        cfg = {
            "PEDAL_OIL_MIN_RAW": int(min(ro, po)),
            "PEDAL_OIL_MAX_RAW": int(max(ro, po)),
            "PEDAL_BRAKE_MIN_RAW": int(min(rb, pb)),
            "PEDAL_BRAKE_MAX_RAW": int(max(rb, pb)),
        }
        warn = []
        for name, rel_v, prs_v in (("油门", ro, po), ("刹车", rb, pb)):
            span = abs(prs_v - rel_v)
            if span < PEDAL_CAL_MIN_SPAN:
                warn.append("%s 的量程只有 %.0f（要 >=%d）—— 是不是没踩到底，或者这一路没接？"
                            % (name, span, PEDAL_CAL_MIN_SPAN))
            elif prs_v < rel_v:
                warn.append("%s 踩到底的原始值(%d)比松开时(%d)小 —— 说明这一路是【反向】的，"
                            "需要在 pinconfig.py 里把 PEDAL_%s_INVERT 设成 1"
                            % (name, int(prs_v), int(rel_v), "OIL" if name == "油门" else "BRAKE"))
        return cfg, warn

    def _show_result(self):
        cfg, warn = self._build_result()
        txt = ("松开:   油门 %.1f   刹车 %.1f\n"
               "踩到底: 油门 %.1f   刹车 %.1f\n"
               "─────────────────────────────\n"
               "PEDAL_OIL_MIN_RAW   = %d\n"
               "PEDAL_OIL_MAX_RAW   = %d\n"
               "PEDAL_BRAKE_MIN_RAW = %d\n"
               "PEDAL_BRAKE_MAX_RAW = %d"
               % (self.rel[0], self.rel[1], self.prs[0], self.prs[1],
                  cfg["PEDAL_OIL_MIN_RAW"], cfg["PEDAL_OIL_MAX_RAW"],
                  cfg["PEDAL_BRAKE_MIN_RAW"], cfg["PEDAL_BRAKE_MAX_RAW"]))
        if warn:
            txt += "\n─────────────────────────────\n⚠️ " + "\n⚠️ ".join(warn)
        self.res_lbl.config(text=txt)
        self._warn = warn

    def _apply(self):
        cfg, warn = self._build_result()
        if warn:
            if not messagebox.askyesno(
                    "结果看起来有问题", "\n\n".join(warn) + "\n\n还是要保存吗？",
                    parent=self.win):
                return
        # 方向：踩满值 < 松开值 = 反向踏板，把 INVERT 一起写进 btn_map.txt
        extra = {}
        extra["PEDAL_OIL_INVERT"] = "1" if self.prs[0] < self.rel[0] else "0"
        extra["PEDAL_BRAKE_INVERT"] = "1" if self.prs[1] < self.rel[1] else "0"
        # 标定值存在 PC 端 btn_map.txt（每次启动自动读取，含 10% 阈值），不再下发 ESP32
        try:
            merged = load_btn_map()
            merged.update({k: str(v) for k, v in cfg.items()})
            merged.update(extra)
            save_btn_map(merged)
            saved = True
        except Exception as e:
            saved = False
            print("⚠️ 写入 btn_map.txt 失败: %s" % e)
            self.gui._log("⚠️ 写入 btn_map.txt 失败: %s" % e)
        # 标定值变了 → 遥测条上那行"标定: 油门 …~(刹车 …~"要跟着更新
        try:
            self.gui.refresh_pedal_cal_status()
        except Exception:
            pass
        msg = []
        msg.append("✅ 已写进 btn_map.txt（PC 端立即生效，每次启动自动读取）"
                   if saved else "⚠️ 写入 btn_map.txt 失败")
        msg.append("归一化现在完全在 PC 端做：raw ≤ MIN×1.1 → 0，raw ≥ MAX×0.9 → 1")
        messagebox.showinfo("踏板标定", "\n".join(msg), parent=self.win)

    def _restart(self):
        self.phase = "released"
        self.rel = self.prs = None
        self.samples = []
        self.pbar.config(value=0)
        self.prog_lbl.config(text="")
        self._show_step()

    def _close(self):
        self._job = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ============================================================
#  SerialMonitor —— "只连串口，不起手柄"
#  ------------------------------------------------------------
#  为什么需要它：
#    以前 GUI 想收到任何数据，都必须点【▶ 启动 Gamepad】。而那个动作会顺带
#    创建一个虚拟 Xbox 手柄、把 16 个按键全映射一遍 —— 对于"我只是想看看数据 /
#    想标定踏板"的人来说完全是多余的，而且没装 ViGEmBus 还会报错。
#    现在【🔌 连接串口】只干一件事：开串口 → 解析帧 → 给界面用。
#
#  和 Gamepad 的关系：串口是独占的，两者只能有一个开着。
#    · 只连串口：能看遥测、能标定踏板、能下发参数（不开手柄）
#    · 启动 Gamepad：它自己去连串口，这时"连接串口"按钮不用点
# ============================================================
class SerialMonitor(object):
    def __init__(self, reader):
        self.reader = reader
        self.last = None          # 最近一帧解析结果
        self._frames = 0
        self._ema_oil = None      # PC 端低通后的踏板原始值
        self._ema_brake = None

    def poll(self):
        """把队列里积压的帧全读掉，只留最后一帧（GUI 15Hz 刷，不需要全留）"""
        if self.reader is None:
            return
        got = 0
        while got < 50:
            pkt = self.reader.get_data(block=False)
            if not pkt:
                break
            got += 1
            _ts, data = pkt
            self.last = data
            self._frames += 1

    def get_telemetry(self):
        """和映射器 get_telemetry() 同样的字段，界面/标定向导直接用"""
        r = self.reader
        d = {
            "angle_norm": 0.0, "angle_deg": 0.0, "torque": 0.0, "current": 0.0,
            "speed": 0.0, "buttons": [], "oil": 0.0, "brake": 0.0,
            "oil_raw": None, "brake_raw": None,
            "esp_k_spring": None, "esp_max_current": None,
            "online": bool(r is not None and r.is_connected),
            "frames": (r.frames_ok if r is not None else 0),
            "port": (r.port if r is not None else ""),
        }
        if self.last is not None:
            angle_deg, torque, now_curr, speed, oil, brake, buttons = self.last
            d.update({"angle_deg": angle_deg, "torque": torque, "current": now_curr,
                      "speed": speed, "buttons": list(buttons or [])})
            # 手柄归一化值在这里自己算（Gamepad 那边算的时候会带转向曲线，
            # 只连串口时就用最简单的 angle_max/灵敏度 线性映射 —— 够画角度标记了）
            try:
                amax = float(d.get("angle_max") or 110.0)
            except Exception:
                amax = 110.0
            n = max(1e-6, amax)
            v = max(-1.0, min(1.0, angle_deg / n))
            d["angle_norm"] = v
            if r is not None and getattr(r, "last_raw", None):
                d["oil_raw"], d["brake_raw"] = r.last_raw
            # 踏板归一化在 PC 端算（ESP32 只发原始值）：EMA 低通 → btn_map.txt 标定 + 10% 阈值
            if d["oil_raw"] is not None:
                self._ema_oil = pedal_ema(self._ema_oil, d["oil_raw"])
            if d["brake_raw"] is not None:
                self._ema_brake = pedal_ema(self._ema_brake, d["brake_raw"])
            _cal = pedal_cal_values()
            d["oil"] = pedal_norm(self._ema_oil, _cal[0], _cal[1], _cal[4])
            d["brake"] = pedal_norm(self._ema_brake, _cal[2], _cal[3], _cal[5])
            if r is not None and getattr(r, "last_applied", None):
                d["esp_k_spring"], d["esp_max_current"] = r.last_applied
        return d


# ============================================================
#  Gamepad 封装（在后台线程跑 gamepad_mapper.py 里的映射器）
# ============================================================
class GamepadWrapper(object):
    def __init__(self, on_status, on_telemetry=None, on_log=None):
        self._on_status = on_status
        self._on_log = on_log
        self._mapper = None
        self._thread = None
        self._map_file = BTN_MAP_PATH

    def start(self):
        if self.is_running():
            return
        if not HAVE_MAPPER:
            self._on_status("❌ 手柄脚本加载失败: %s" % _MAPPER_ERR)
            return
        try:
            # silent=True：不让它往控制台刷状态行（GUI 里有日志面板）
            self._mapper = _MAPPER.XiaomiWheelGamepad(
                use_serial=True, map_file=self._map_file, silent=True)
            # ★ 把映射器的输出【转发到 GUI 的日志面板】。
            #   silent=True 时它的 _out() 什么都不打印，于是"串口找不到/被占用/自动扫描
            #   扫到了哪个口"这些关键信息在 GUI 里完全看不见 —— 用户只看到遥测一直是"-"。
            #   这里在实例上替换 _out：既进日志面板，也照常打到控制台。
            if self._on_log is not None:
                _orig_out = self._mapper._out

                def _tee(msg, _o=_orig_out):
                    try:
                        _o(msg)          # silent=True 时这句是空操作
                    except Exception:
                        pass
                    self._on_log(msg)
                self._mapper._out = _tee
        except Exception as e:
            self._on_status("❌ 创建映射器失败: %s: %s" % (type(e).__name__, e))
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._on_status("🟢 Gamepad 已启动")
        if self._on_log is not None:
            self._on_log("Gamepad 启动中…（会自动扫描串口并连接）")

    def _run(self):
        try:
            self._mapper.start()
        except Exception as e:
            self._on_status("❌ 运行出错: %s: %s" % (type(e).__name__, e))

    def get_telemetry(self):
        if self._mapper is None:
            return None
        try:
            return self._mapper.get_telemetry()
        except Exception:
            return None

    def stop(self):
        if self._mapper is not None:
            try:
                self._mapper.stop()      # 只置停止标志，收尾在主循环的 finally
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._mapper = None
        self._thread = None
        self._on_status("⚫ 已停止")

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()


# ============================================================
#  主窗口
# ============================================================
class ForceCurvePanel(ttk.Frame):
    """力量曲线（蓝）：横轴=方向盘角度(°)、纵轴=力量(A，上限 5A)，左右对称。

    拖动蓝点改力量；右键空白加点、右键点删点。越出末点按末段斜率外推
    （把最后一个点拉高 = 限位外越来越硬）。改完自动保存 + 下发 <FCURVE,...>。
    """

    def __init__(self, parent, angle_max=110.0, k_spring=0.05,
                 on_curve_change=None):
        super().__init__(parent)
        self.angle_max = float(angle_max)
        self.max_current = FORCE_Y_MAX       # 纵坐标上限 5A（用户设定，到不了 15A 没必要画那么高）
        self.on_curve_change = on_curve_change
        self.drag_idx = None

        xs, ys = load_force_json()
        if xs and len(xs) >= 2:
            # 加载时把超出 angle_max 的点丢掉（旧 json 里 x=120 这种点会画出界看不见），
            # 丢完不足 2 个就退回 7 点默认
            keep = [(x, y) for x, y in zip(xs, ys) if 0.0 <= x <= self.angle_max]
            if len(keep) >= 2:
                self.xs = [p[0] for p in keep]
                self.ys = [p[1] for p in keep]
            else:
                self._init_defaults(k_spring)
        else:
            self._init_defaults(k_spring)

        self.figure = Figure(figsize=(6.2, 2.0), dpi=100)
        self.ax = self.figure.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self._draw()

    def _init_defaults(self, k):
        # 7 个样本点（均匀分布在 0~angle_max），默认线性 K_SPRING×角度
        a = self.angle_max
        self.xs = [a * i / 6.0 for i in range(7)]
        self.ys = [k * x for x in self.xs]

    def set_linear(self, k, amax):
        self.angle_max = float(amax)
        self._init_defaults(k)
        self._draw()
        self._notify()

    def set_angle_max(self, amax):
        self.angle_max = float(amax)
        self.xs[-1] = self.angle_max
        self._draw()
        self._notify()

    def get_points(self):
        return [(round(x, 1), round(y, 3)) for x, y in zip(self.xs, self.ys)]

    def _notify(self):
        if self.on_curve_change:
            self.on_curve_change()

    def _draw(self):
        ensure_cjk_font()
        self.ax.clear()
        if len(self.xs) < 2:
            self.canvas.draw_idle()
            return
        self.ax.plot(self.xs, self.ys, "-o", color="#1f77b4", lw=2, ms=6,
                     label="力量曲线")
        k_last = (self.ys[-1] - self.ys[-2]) / max(1e-6, self.xs[-1] - self.xs[-2])
        self.ax.plot([self.xs[-1], self.angle_max],
                     [self.ys[-1], self.ys[-1] + k_last * (self.angle_max - self.xs[-1])],
                     "--", color="#1f77b4", lw=1.2, alpha=0.55,
                     label="末段外推（限位外）")
        self.ax.set_xlim(-2, self.angle_max + 2)
        self.ax.set_ylim(-0.2, self.max_current * 1.05)
        self.ax.set_xlabel("方向盘角度 (°)  —— 左右对称")
        self.ax.set_ylabel("力量 (A)")
        self.ax.grid(True, alpha=0.3)
        self.ax.legend(loc="upper left", fontsize=8)
        self.ax.set_title("力量曲线（蓝，7 样本点，上限 5A）—— 曲线接管弹簧项，阻尼照常生效",
                          fontsize=9)
        self.canvas.draw_idle()

    def _find_point(self, mx, my):
        if not self.xs:
            return None
        px = np.array(self.xs)
        py = np.array(self.ys)
        d2 = (px - mx) ** 2 + ((py - my) / max(0.01, self.max_current)) ** 2
        i = int(np.argmin(d2))
        if abs(px[i] - mx) < self.angle_max * 0.06 and abs(py[i] - my) < self.max_current * 0.1:
            return i
        return None

    def _on_press(self, event):
        if event.inaxes is not self.ax or event.xdata is None:
            return
        idx = self._find_point(event.xdata, event.ydata)
        if event.button == 3:
            if idx is not None:
                self._remove_point(idx)
            else:
                self._add_point(event.xdata, event.ydata)
            return
        self.drag_idx = idx

    def _on_release(self, event):
        if self.drag_idx is not None:
            self.drag_idx = None
            self._notify()

    def _on_motion(self, event):
        if self.drag_idx is None or event.inaxes is not self.ax or event.xdata is None:
            return
        self._move_point(self.drag_idx, event.xdata, event.ydata)

    def _move_point(self, idx, nx, ny):
        lo = self.xs[idx - 1] + 1.0 if idx > 0 else 0.0
        hi = self.xs[idx + 1] - 1.0 if idx < len(self.xs) - 1 else self.angle_max
        nx = max(lo, min(hi, nx))
        ny = max(0.0, min(self.max_current, ny))
        self.xs[idx] = nx
        self.ys[idx] = ny
        self._draw()

    def _add_point(self, x, y):
        i = 0
        while i < len(self.xs) and self.xs[i] < x:
            i += 1
        self.xs.insert(i, max(0.0, min(self.angle_max, x)))
        self.ys.insert(i, max(0.0, min(self.max_current, y)))
        self._draw()
        self._notify()

    def _remove_point(self, idx):
        if len(self.xs) <= 2:
            return
        del self.xs[idx]
        del self.ys[idx]
        self._draw()
        self._notify()


class SteeringConfigGUI(object):
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("小米关节电机 力控方向盘 — 配置界面")
        self.root.geometry("1400x880")
        self.root.minsize(1150, 720)
        self._has_icon = apply_window_icon(self.root)
        self._tk_font = setup_tk_font(self.root)

        # 日志：先塞队列，主线程统一倒进面板（映射器在后台线程刷日志）
        self._log_text = None
        self._log_queue = []
        self._log_lock = threading.Lock()
        self._gp = GamepadWrapper(on_status=self._on_gp_status, on_log=self._log)
        # 只连串口（不起手柄）用的监听器；None = 没连
        self._monitor = None
        self._got_frame = False       # 收到过第一帧没（用来提示"数据通了"）

        # 改动立即下发（拖滑条自动发 <CFG>，不用点按钮）
        self._auto_push = tk.BooleanVar(value=True)
        self._push_job = None
        self._service_armed = False    # RTUPOUT+LTUPOUT 组合键边沿触发用

        toolbar = ttk.Frame(self.root, padding=6)
        toolbar.pack(fill=tk.X)
        self._make_toolbar(toolbar)

        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True, padx=6)

        left_col = ttk.Frame(main)
        left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.spline_panel = SplineEditorPanel(
            left_col, angle_max=self._get_angle_max(), on_spline_change=self._on_any_change)
        self.spline_panel.pack(fill=tk.BOTH, expand=True)
        self._curve_job = None
        self.force_panel = ForceCurvePanel(
            left_col, angle_max=self._get_angle_max(),
            k_spring=self._get_k_spring(), on_curve_change=self._on_force_curve_change)
        self.force_panel.pack(fill=tk.X)
        ttk.Separator(main, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=3)

        self.param_panel = ParamPanel(
            main,
            on_param_change=self._on_any_change,
            on_angle_max_change=self._on_angle_max_changed,
            on_deadzone_change=self.spline_panel.set_thresholds,
            on_push_request=self._schedule_push)
        self.param_panel.pack(side=tk.RIGHT, fill=tk.Y)

        # ---- 底部：按钮 + 遥测 ----
        bottom = ttk.Frame(self.root, padding=(6, 4, 6, 6))
        bottom.pack(fill=tk.X)
        ttk.Button(bottom, text="🔄 曲线恢复线性",
                   command=self._reset_spline).pack(side=tk.LEFT, padx=2)
        ttk.Button(bottom, text="📈 力量恢复线性",
                   command=self._reset_force_curve).pack(side=tk.LEFT, padx=2)
        ttk.Button(bottom, text="📋 生成 pinconfig.py 片段",
                   command=self._show_pinconfig).pack(side=tk.LEFT, padx=2)
        self._status_label = ttk.Label(bottom, text="", foreground="gray")
        self._status_label.pack(side=tk.RIGHT, padx=6)

        # 遥测条
        tele = ttk.LabelFrame(self.root, text=" 实时遥测 ", padding=6)
        tele.pack(fill=tk.X, padx=6, pady=(0, 6))
        self._tele_vars = {}
        for i, (key, label, width) in enumerate((
                ("port", "端口", 16), ("frames", "帧数", 8),
                ("angle_deg", "角度(°)", 10), ("angle_norm", "手柄", 8),
                ("torque", "力矩(A)", 10), ("current", "实测(A)", 10),
                ("speed", "转速(°/s)", 11), ("buttons", "按键", 30))):
            ttk.Label(tele, text=label + ":").grid(row=0, column=i * 2, sticky="e", padx=(6, 2))
            v = tk.StringVar(value="-")
            ttk.Label(tele, textvariable=v, width=width, anchor="w",
                      foreground="#0055aa").grid(row=0, column=i * 2 + 1, sticky="w")
            self._tele_vars[key] = v

        # ---- 脚踏板那一行 ----
        # 为什么单独给一行：踩踏板的时候"一个 0~1 的数"远不如"一根条"直观，
        # 而且标定踏板时必须同时看到【归一化值】和【原始 ADC 值】——
        # 归一化值看效果（松开 0.000 / 踩到底 1.000），原始值才是标定要用的东西。
        prow = ttk.Frame(tele)
        prow.grid(row=1, column=0, columnspan=16, sticky="w", pady=(6, 0))
        ttk.Label(prow, text="脚踏板:").pack(side=tk.LEFT, padx=(6, 4))
        self._pedal_bars = {}
        self._pedal_vals = {}
        for key, label in (("oil", "油门"), ("brake", "刹车")):
            ttk.Label(prow, text=label).pack(side=tk.LEFT, padx=(10, 3))
            bar = ttk.Progressbar(prow, length=130, maximum=1.0)
            bar.pack(side=tk.LEFT)
            v = tk.StringVar(value="-")
            ttk.Label(prow, textvariable=v, width=20, anchor="w",
                      foreground="#0055aa").pack(side=tk.LEFT, padx=(4, 0))
            self._pedal_bars[key] = bar
            self._pedal_vals[key] = v
        self._pedal_cal_var = tk.StringVar(value="")
        ttk.Label(prow, textvariable=self._pedal_cal_var).pack(side=tk.LEFT, padx=(14, 0))
        self.refresh_pedal_cal_status()

        # ---- 下发校验那一行 ----
        # 直接回答"我拖了滑条，到底真的下发到 ESP32 了没有"：
        # ESP32 每帧回传它【正在用】的 K_SPRING / MAX_CURRENT（第 9、10 字段），
        # 这里拿滑条值和它逐帧对比 —— 相等=生效；不等=没发出去/没应用/固件太旧。
        vrow = ttk.Frame(tele)
        vrow.grid(row=2, column=0, columnspan=16, sticky="w", pady=(4, 0))
        ttk.Label(vrow, text="下发校验:").pack(side=tk.LEFT, padx=(6, 4))
        self._verify_var = tk.StringVar(value="等收到数据后自动对比（ESP32 每帧回传它正在用的值）")
        self._verify_lbl = ttk.Label(vrow, textvariable=self._verify_var, foreground="gray")
        self._verify_lbl.pack(side=tk.LEFT)

        # ---- 日志面板 ----
        # 为什么要它：以前 GUI 把映射器的输出全静默掉了（silent=True），
        # 结果连"串口没插/被占用/找不到 CH340"这种关键信息都看不见 ——
        # 用户只能看到遥测条一直是"-"，完全不知道发生了什么。
        self._log_box_frame = ttk.LabelFrame(self.root, text=" 日志（串口/连接/标定 全过程） ",
                                             padding=4)
        self._log_box_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        logrow = ttk.Frame(self._log_box_frame)
        logrow.pack(fill=tk.BOTH, expand=True)
        self._log_text = tk.Text(logrow, height=9, wrap=tk.NONE,
                                 font=("Consolas", 9), background="#fbfbfb")
        _lsb = ttk.Scrollbar(logrow, orient=tk.VERTICAL, command=self._log_text.yview)
        self._log_text.configure(yscrollcommand=_lsb.set, state=tk.DISABLED)
        self._log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        _lsb.pack(side=tk.RIGHT, fill=tk.Y)
        lbtn = ttk.Frame(self._log_box_frame)
        lbtn.pack(fill=tk.X, pady=(3, 0))
        ttk.Button(lbtn, text="清空日志", command=self._clear_log).pack(side=tk.LEFT)
        self._log_autoscroll = tk.BooleanVar(value=True)
        ttk.Checkbutton(lbtn, text="自动滚到底", variable=self._log_autoscroll).pack(
            side=tk.LEFT, padx=6)
        # 面板建好了：把启动阶段攒下的日志补进去
        self._drain_log()
        self._log("欢迎使用。要收数据至少做一件事：")
        self._log("  · 只想看数据/标定踏板 → 点工具栏【🔌 连接串口】（不开手柄，不影响玩游戏）")
        self._log("  · 想当手柄用              → 点【▶ 启动 Gamepad】（会自动连串口）")
        self._log("串口是独占的：Thonny / 串口调试助手 占着口的时候这里会连不上。")
        self._log("📌 下发的参数会固化到 ESP32 板载 wheel_cfg.txt（断电重启也不丢）；")
        self._log("   想回到 pinconfig.py 写死的值 → 点工具栏【🗑 清除ESP32固化】")

        self._update_status()
        if not HAVE_MAPPER:
            self._update_status("⚠️ 手柄脚本未加载: %s" % _MAPPER_ERR)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll()
        self.root.mainloop()

    # ---------- 工具栏 ----------
    def _make_toolbar(self, parent):
        ttk.Button(parent, text="📂 载入配置", command=self._load_profile).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(parent, text="💾 另存配置", command=self._save_profile).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(parent, text="📄 打开btn_map.txt",
                   command=self._open_btn_map).pack(side=tk.LEFT, padx=2)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        # ★ 串口连接（独立于 Gamepad）：
        #   只开串口收数据 —— 不开虚拟手柄、不改按键映射。
        #   想看遥测、想标定踏板 用这个就够了；真要玩游戏才点【▶ 启动 Gamepad】。
        self._btn_conn = ttk.Button(parent, text="🔌 连接串口", command=self._toggle_serial)
        self._btn_conn.pack(side=tk.LEFT, padx=2)
        self._serial_status = ttk.Label(parent, text="⚫ 串口未连接", foreground="gray")
        self._serial_status.pack(side=tk.LEFT, padx=6)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(parent, text="▶ 启动 Gamepad", command=self._start_gp).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(parent, text="■ 停止 Gamepad", command=self._stop_gp).pack(
            side=tk.LEFT, padx=2)
        self._gp_status = ttk.Label(parent, text="⚫ 未运行", foreground="gray")
        self._gp_status.pack(side=tk.LEFT, padx=10)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(parent, text="🎯 踏板标定", command=self._open_pedal_cal).pack(
            side=tk.LEFT, padx=2)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Checkbutton(parent, text="改动立即下发到 ESP32",
                        variable=self._auto_push).pack(side=tk.LEFT, padx=2)
        ttk.Button(parent, text="📤 立即下发", command=self._push_params).pack(
            side=tk.LEFT, padx=2)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(parent, text="🗑 清除ESP32固化",
                   command=self._clear_esp_cfg).pack(side=tk.LEFT, padx=2)
        ttk.Separator(parent, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(parent, text="📳 测试震动",
                   command=self._test_vibration).pack(side=tk.LEFT, padx=2)
        ttk.Button(parent, text="🔧 电机服务",
                   command=self._send_motor_service).pack(side=tk.LEFT, padx=2)

    # ---------- 日志 ----------
    def _log(self, msg):
        """
        往日志面板追加一行（带时间戳）。

        线程安全做法：**先塞进队列**，由主线程的 _poll_once() 统一倒进面板。
        为什么不直接用 root.after(0, ...)：Tk 的 after() 从别的线程调并不安全
        （官方只保证主线程用），映射器又是在后台线程里刷日志的。
        主线程自己调的话顺手立刻倒一次，这样点按钮能马上看到。
        """
        try:
            text = "[%s] %s\n" % (time.strftime("%H:%M:%S"), msg)
        except Exception:
            text = "%s\n" % msg
        try:
            with self._log_lock:
                self._log_queue.append(text)
        except Exception:
            return
        if self._log_text is not None and \
                threading.current_thread() is threading.main_thread():
            self._drain_log()

    def _drain_log(self):
        """把队列里的日志行倒进面板（只在主线程调用）"""
        if self._log_text is None:
            return
        try:
            with self._log_lock:
                items = self._log_queue
                self._log_queue = []
        except Exception:
            return
        for t in items:
            self._log_append(t)

    def _log_append(self, text):
        try:
            self._log_text.configure(state=tk.NORMAL)
            self._log_text.insert(tk.END, text)
            # 只留最近 500 行，防止跑久了吃内存
            if int(self._log_text.index("end-1c").split(".")[0]) > 500:
                self._log_text.delete("1.0", "100.0")
            self._log_text.configure(state=tk.DISABLED)
            if self._log_autoscroll.get():
                self._log_text.see(tk.END)
        except Exception:
            pass

    def _clear_log(self):
        try:
            self._log_text.configure(state=tk.NORMAL)
            self._log_text.delete("1.0", tk.END)
            self._log_text.configure(state=tk.DISABLED)
        except Exception:
            pass

    # ---------- 串口连接（独立于 Gamepad） ----------
    def _toggle_serial(self):
        if self._monitor is not None:
            self._disconnect_serial()
        else:
            self._connect_serial()

    def _connect_serial(self):
        """
        只连串口：开 → 解析帧 → 供遥测条/曲线/踏板标定用。
        **不开**虚拟手柄，所以不影响你玩游戏，也不需要 ViGEmBus。
        Gamepad 已经在跑的话不用点这个（它自己连着口）。
        """
        if self._gp.is_running():
            self._log("Gamepad 已经在跑，串口由它管着（不用再点连接）")
            return
        if self._monitor is not None:
            return
        reader, err = self._open_temp_link()
        if reader is None:
            self._log("❌ 连不上串口: %s" % err)
            self._log("   排查：① USB-TTL 插了吗 ② 端口下拉选 AUTO 让它自己扫 CH340 "
                      "③ Thonny / 串口调试助手是不是占着口 ④ ESP32 上电了吗")
            self._serial_status.config(text="🔴 连接失败", foreground="#c00")
            self._update_status("❌ 串口连不上（详见日志）")
            return
        self._monitor = SerialMonitor(reader)
        self._got_frame = False
        self._btn_conn.config(text="✖ 断开串口")
        self._serial_status.config(text="🟢 串口已连接", foreground="#0a0")
        self._log("✅ 串口已连接: %s @ %s" % (reader.port, reader.baudrate))
        self._log("   现在遥测条/曲线上的角度标记应该在动了；没动就看下一行的提示")
        self._update_status("🟢 串口已连接")
        self.root.after(300, self._push_force_curve)   # 连上就把力量曲线补发给 ESP32

    def _disconnect_serial(self):
        if self._monitor is None:
            return
        try:
            self._monitor.reader.drop_connection()
        except Exception:
            pass
        self._log("已断开串口")
        self._monitor = None
        self._btn_conn.config(text="🔌 连接串口")
        self._serial_status.config(text="⚫ 串口未连接", foreground="gray")
        self.spline_panel.clear_angle()
        for v in self._tele_vars.values():
            v.set("-")
        self._update_pedal_row(None)
        self._update_status("已断开串口")

    # ---------- 踏板标定向导 ----------
    def _open_pedal_cal(self):
        """
        打开踏板标定向导。标定搬到 PC 端做（原因见 PedalCalWizard 的注释）：
        ESP32 只管把踏板【原始值】随遥测帧发上来，算标定和引导用户都在这里。
        """
        if not HAVE_MAPPER:
            messagebox.showwarning("踏板标定", "手柄脚本未加载: %s" % _MAPPER_ERR)
            return
        self._pedal_wizard = PedalCalWizard(self)

    # ---------- 给向导用的两个接口 ----------
    def telemetry(self):
        """一包实时遥测（含 oil_raw / brake_raw）。没在跑时返回 None"""
        try:
            return self._gp.get_telemetry()
        except Exception:
            return None

    def send_frame(self, frame):
        """把一帧原样发给 ESP32（向导下发标定值用）。走的是和"立即下发"同一条路"""
        mapper = self._gp._mapper
        if mapper is not None and mapper.reader is not None \
                and mapper.reader.is_connected:
            return bool(mapper.reader.write_line(frame))
        reader, err = self._open_temp_link()
        if reader is None:
            self._update_status("⚠️ 串口没通，标定值没发出去（已存盘，下次自动补发）")
            return False
        try:
            ok = reader.write_line(frame)
            time.sleep(0.12)
        finally:
            try:
                reader.drop_connection()
            except Exception:
                pass
        return bool(ok)

    # ---------- 配置读写 ----------
    def _open_btn_map(self):
        """用系统默认应用（记事本等）打开 btn_map.txt；改完存盘即热重载"""
        try:
            os.startfile(BTN_MAP_PATH)
            self._log("📄 已用默认应用打开 btn_map.txt（改完存盘即热重载）")
        except Exception as e:
            messagebox.showerror("打开失败", "打不开 btn_map.txt:\n%s" % e)

    def _load_profile(self):
        path = filedialog.askopenfilename(
            title="载入配置", initialdir=SCRIPT_DIR,
            filetypes=[("JSON", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            messagebox.showerror("载入失败", "无法读取文件:\n%s" % e)
            return
        params = data.get("params", {})
        self.param_panel.set_values(params)
        pts = data.get("spline_points", [])
        amax = int(float(params.get("angle_max", data.get("angle_max", 110))))
        if len(pts) >= 2:
            self.spline_panel.control_xs = [float(p[0]) for p in pts]
            self.spline_panel.control_ys = [float(p[1]) for p in pts]
        else:
            self.spline_panel._init_defaults()
        self.spline_panel.angle_max = amax
        self.spline_panel._draw()
        fpts = data.get("force_points", [])
        if len(fpts) >= 2:
            self.force_panel.xs = [float(p[0]) for p in fpts]
            self.force_panel.ys = [float(p[1]) for p in fpts]
            self.force_panel.angle_max = amax
            self.force_panel._draw()
        save_btn_map({k: ("%g" % v if isinstance(v, float) else str(v))
                      for k, v in params.items()})
        save_spline_json(self.spline_panel.control_xs,
                         self.spline_panel.control_ys, amax)
        self._update_status("已载入: %s" % os.path.basename(path))

    def _save_profile(self):
        path = filedialog.asksaveasfilename(
            title="另存配置", initialdir=SCRIPT_DIR, defaultextension=".json",
            initialfile="steering_profile.json",
            filetypes=[("JSON", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        xs, ys = self.spline_panel.get_spline_data()
        fpts = self.force_panel.get_points()
        data = {
            "version": 2,
            "target": "xiaomi_joint_motor",
            "angle_max": self.spline_panel.angle_max,
            "params": self.param_panel.get_all_values(),
            "spline_points": [[round(xs[i], 2), round(ys[i], 4)]
                              for i in range(len(xs))],
            "force_points": fpts,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        self._update_status("已保存: %s" % os.path.basename(path))

    def _get_angle_max(self):
        cfg = load_btn_map()
        try:
            return int(float(cfg.get("angle_max", "110")))
        except (TypeError, ValueError):
            return 110

    # ---------- 下发参数 ----------
    def _open_temp_link(self):
        """
        Gamepad 没在跑时，临时开一下串口（用完就关），这样"只调参不玩游戏"也能下发。
        返回 (reader, 错误信息)
        """
        if not HAVE_MAPPER:
            return None, "手柄脚本未加载: %s" % _MAPPER_ERR
        port = self.param_panel._selected_port()
        try:
            baud = int(self.param_panel._baud_var.get())
        except (TypeError, ValueError):
            baud = 115200
        try:
            r = _MAPPER.ESP32SerialReader(
                port=port, baudrate=baud, quiet=True,
                autodetect=(str(port).upper() == "AUTO"))
            r._auto_port_fallback = True          # 写死的口不在就自动找 CH340
            if r.connect():
                return r, None
            return None, (r.last_conn_error or "连不上串口")
        except Exception as e:
            return None, "%s: %s" % (type(e).__name__, e)

    def _build_cfg_frame(self):
        params = self.param_panel.get_esp_params()
        if not params:
            return None
        parts = ["%s=%g" % (k, v) for k, v in params.items()]
        return "<CFG," + ",".join(parts) + ">\n"

    def _send_cfg(self, verbose=True):
        """把当前参数发给 ESP32。Gamepad 在跑就用它的链路，否则临时开串口"""
        frame = self._build_cfg_frame()
        if frame is None:
            if verbose:
                messagebox.showinfo("提示", "没有可下发的参数")
            return False

        # 1) Gamepad 在跑 -> 直接用它的串口
        #    这里直接查 mapper.reader，不依赖 get_telemetry()（万一它返回 None，
        #    会误判成"没在跑"而去临时开串口，和自己在同一个口上打架）
        mapper = self._gp._mapper
        if mapper is not None and mapper.reader is not None \
                and mapper.reader.is_connected:
            ok = mapper.reader.write_line(frame)
            if verbose:
                self._update_status("✅ 已下发参数（经 Gamepad）" if ok else "❌ 下发失败")
            self._mark_push(frame, ok, "经 Gamepad")
            return bool(ok)

        # 2) Gamepad 没跑 -> 临时开串口发一帧再关
        reader, err = self._open_temp_link()
        if reader is None:
            if verbose:
                messagebox.showwarning(
                    "下发失败",
                    "打不开串口，参数没发出去。\n\n原因: %s\n\n"
                    "常见原因：\n"
                    "  · 串口被别的程序占着（串口调试助手 / Thonny / 另一个脚本）\n"
                    "  · USB-TTL 没插，或端口号变了（下拉框选 AUTO 可自动扫描）\n\n"
                    "（参数已经写进 btn_map.txt，串口通了之后会自动补发）" % err)
            else:
                self._update_status("⚠️ 串口没通，参数已存盘、联网后自动补发")
            self._mark_push(frame, False, err)
            return False
        try:
            ok = reader.write_line(frame)
            time.sleep(0.12)           # 等字节发完再关，避免被截断
        finally:
            try:
                reader.drop_connection()   # 用完立刻释放，别一直占着口
            except Exception:
                pass
        if verbose:
            self._update_status("✅ 已下发参数（临时连接）" if ok else "❌ 下发失败")
        self._mark_push(frame, ok, "临时连接")
        return bool(ok)

    def _mark_push(self, frame, ok, how, what=None):
        """
        把这次下发记下来（日志面板 + 永久状态栏），**成功失败都记**。
        为什么：以前"改动立即下发"失败时只有状态栏闪 2.5 秒的一句话，
        用户拖完滑条发现手感没变，完全不知道是因为"根本没发出去"还是"发了没生效"。

        what=None  → 参数下发 <CFG>：记日志 + 更新【下发校验】行 + 提示 ESP32 会固化
        what="清除固化" → <RESET>：只记日志，不动校验行
        """
        try:
            if ok:
                self._log("📤 已下发%s（%s）: %s"
                          % ((" " + what) if what else " 参数", how, frame.strip()))
                if what is None:
                    self._log("    ESP32 收到后会固化到板载 wheel_cfg.txt —— 断电重启也不丢；"
                              "想回到 pinconfig.py 写死的值 → 【🗑 清除ESP32固化】")
                    if hasattr(self, "_verify_var"):
                        self._verify_var.set("📤 已发送，等 ESP32 回读帧确认…（变绿 = 生效了）")
                        self._verify_lbl.config(foreground="gray")
            else:
                self._log("❌ %s下发失败（%s）: %s" %
                          ((what or "参数"), how, frame.strip()))
                if what is None:
                    self._log("    串口没通，参数只在本地 btn_map.txt 里（下次启动自动补发）")
                    if hasattr(self, "_verify_var"):
                        self._verify_var.set("❌ 下发失败，ESP32 收不到 —— 看日志找原因")
                        self._verify_lbl.config(foreground="#c00")
        except Exception:
            pass

    def _clear_esp_cfg(self):
        """
        🗑 发 <RESET>：删掉 ESP32 上的固化参数文件（wheel_cfg.txt）。
        适合：调乱了想回到 pinconfig.py 的默认值；或想彻底重新调。
        PC 端 btn_map.txt 不受影响；下次下发参数会重新固化。
        """
        if not messagebox.askyesno(
                "清除 ESP32 固化参数",
                "这会删除 ESP32 板载的 wheel_cfg.txt。\n\n"
                "之后重启 ESP32，参数会回到 pinconfig.py 里写死的值。\n"
                "（PC 端 btn_map.txt 不受影响；下次下发参数会重新固化。）\n\n"
                "确定清除吗？"):
            return
        frame = "<RESET>\n"
        # 1) Gamepad 在跑 -> 用它的串口
        mapper = self._gp._mapper
        if mapper is not None and mapper.reader is not None \
                and mapper.reader.is_connected:
            ok = mapper.reader.write_line(frame)
            self._mark_push(frame, ok, "经 Gamepad", what="清除固化")
            self._update_status("✅ 清除命令已下发" if ok else "❌ 清除命令下发失败")
            return
        # 2) 临时开串口发
        reader, err = self._open_temp_link()
        if reader is None:
            self._mark_push(frame, False, err, what="清除固化")
            messagebox.showwarning("清除失败",
                                   "打不开串口，<RESET> 没发出去。\n\n原因: %s" % err)
            return
        try:
            ok = reader.write_line(frame)
            time.sleep(0.12)           # 等字节发完再关，避免被截断
        finally:
            try:
                reader.drop_connection()
            except Exception:
                pass
        self._mark_push(frame, ok, "临时连接", what="清除固化")
        self._update_status("✅ 清除命令已下发（临时连接）" if ok else "❌ 清除命令下发失败")

    # ---------- 📳 测试震动 ----------
    def _test_vibration(self):
        ok = self.send_frame("<V,1.0,0.0>\n")
        self._log("📳 测试震动: <V,1.0,0.0>（左震 → 方向盘往右顶）→ %s"
                  % ("已发送" if ok else "发送失败（串口没通）"))
        if ok:
            self.root.after(200, self._test_vibration_right)

    def _test_vibration_right(self):
        ok = self.send_frame("<V,0.0,1.0>\n")
        self._log("📳 测试震动: <V,0.0,1.0>（右震 → 方向盘往左顶）→ %s"
                  % ("已发送" if ok else "发送失败（串口没通）"))

    # ---------- 🔧 电机服务 ----------
    def _send_motor_service(self):
        """发 <SERVICE>：ESP32 做 复位→使能→重设电流直接控制模式→电流归零。
        触发方式：工具栏【🔧 电机服务】按钮，或方向盘上 RTUPOUT+LTUPOUT 同按（自动）。"""
        ok = self.send_frame("<SERVICE>\n")
        self._log("🔧 电机服务 <SERVICE>（复位→使能→重设模式→归零）→ %s"
                  % ("已发送" if ok else "发送失败（串口没通）"))
        return ok

    # ---------- 力量曲线 ----------
    def _get_k_spring(self):
        try:
            v = load_btn_map().get("K_SPRING")
            return float(v) if v is not None else 0.05
        except (TypeError, ValueError):
            return 0.05

    def _on_force_curve_change(self):
        pts = self.force_panel.get_points()
        save_force_json([p[0] for p in pts], [p[1] for p in pts])
        if self._curve_job is not None:
            try:
                self.root.after_cancel(self._curve_job)
            except Exception:
                pass
        self._curve_job = self.root.after(400, self._push_force_curve)

    def _push_force_curve(self):
        self._curve_job = None
        pts = self.force_panel.get_points()
        save_force_json([p[0] for p in pts], [p[1] for p in pts])
        frame = "<FCURVE," + ",".join("%g:%g" % (x, y) for x, y in pts) + ">\n"
        ok = self.send_frame(frame)
        self._log("📈 力量曲线（%d 点）→ %s（弹簧项已由曲线接管，K_SPRING 滑条失效）"
                  % (len(pts), "已下发" if ok else "下发失败（串口没通）"))
        return ok

    def _reset_force_curve(self):
        self.force_panel.set_linear(self._get_k_spring(), self._get_angle_max())
        self._log("📈 力量曲线已恢复线性（K_SPRING × 角度）")

    # ---------- 防抖：拖滑条时不要每个像素都发一帧 ----------
    def _schedule_push(self):
        if not self._auto_push.get():
            return
        if self._push_job is not None:
            try:
                self.root.after_cancel(self._push_job)
            except Exception:
                pass
        self._push_job = self.root.after(350, self._do_scheduled_push)

    def _do_scheduled_push(self):
        self._push_job = None
        self._send_cfg(verbose=False)

    def _push_params(self):
        self._send_cfg(verbose=True)

    def _show_pinconfig(self):
        """把当前值排成可直接粘进 ESP32 pinconfig.py 的片段"""
        params = self.param_panel.get_esp_params()
        lines = ["# ==== 由配置界面生成：粘到 firmware/pinconfig.py 的第四~六节 ===="]
        for k in (ESP_PARAM_NAMES or sorted(params)):
            if k in params:
                lines.append("%s = %g" % (k, params[k]))
        text = "\n".join(lines)

        win = tk.Toplevel(self.root)
        win.title("复制到 pinconfig.py")
        win.geometry("460x420")
        ttk.Label(win, text="其实不用抄了：下发的参数已经固化在 ESP32 的 wheel_cfg.txt（重启也不丢）。\n"
                            "只有想把这些值变成 pinconfig.py 里的永久默认值（脱离 wheel_cfg.txt 也生效）"
                            "才需要粘贴：", wraplength=430).pack(anchor="w", padx=8, pady=6)
        box = tk.Text(win, wrap="none")
        box.pack(fill=tk.BOTH, expand=True, padx=8)
        box.insert("1.0", text)
        btn_row = ttk.Frame(win)
        btn_row.pack(fill=tk.X, padx=8, pady=6)

        def _copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self._update_status("已复制到剪贴板")

        ttk.Button(btn_row, text="📋 复制", command=_copy).pack(side=tk.LEFT)
        ttk.Button(btn_row, text="关闭", command=win.destroy).pack(side=tk.RIGHT)

    # ---------- Gamepad 控制 ----------
    def _start_gp(self):
        if self._gp.is_running():
            messagebox.showinfo("提示", "Gamepad 已在运行")
            return
        # 串口是独占的：只连了串口的话要先让开，否则手柄脚本连不上
        if self._monitor is not None:
            self._log("准备启动 Gamepad：先断开【只连串口】那条连接，把口让出来")
            self._disconnect_serial()
        self._gp.start()
        self.root.after(800, self._push_force_curve)   # 等它连上串口后补发力量曲线

    def _stop_gp(self):
        if not self._gp.is_running():
            messagebox.showinfo("提示", "Gamepad 未在运行")
            return
        self._gp.stop()
        self.spline_panel.clear_angle()

    def _on_gp_status(self, msg):
        self.root.after(0, lambda: self._gp_status.config(
            text=msg[:46],
            foreground="green" if "🟢" in msg else "red" if "❌" in msg else "gray"))

    # ---------- 轮询遥测 ----------
    def _poll(self):
        self._poll_once()
        self.root.after(100, self._poll)     # 10Hz 足够界面刷新；15Hz 每帧重画太卡

    def _poll_once(self):
        """刷新一次界面（拆出来是为了能单测：定时器在测试里是被禁掉的）"""
        self._drain_log()      # 后台线程（映射器）攒下的日志在这里倒进面板
        # 只连串口时：先把 reader 队列里的帧读出来（不读的话队列会满、遥测一直不动）
        if self._monitor is not None and not self._gp.is_running():
            self._monitor.poll()
            # 连上了但一帧都没收到 → 提示一次（免得用户盯着 "-" 发呆）
            if not self._got_frame and self._monitor.get_telemetry()["frames"] > 0:
                self._got_frame = True
                self._log("✅ 收到第一帧了（遥测条和曲线上的角度标记应该都在动）")
        tele = self.telemetry()
        if tele:
            self._tele_vars["port"].set(tele.get("port") or "-")
            self._tele_vars["frames"].set(str(tele.get("frames", 0)))
            self._tele_vars["angle_deg"].set("%+.1f" % tele.get("angle_deg", 0.0))
            self._tele_vars["angle_norm"].set("%+.2f" % tele.get("angle_norm", 0.0))
            self._tele_vars["torque"].set("%+.3f" % tele.get("torque", 0.0))
            self._tele_vars["current"].set("%+.3f" % tele.get("current", 0.0))
            self._tele_vars["speed"].set("%+.0f" % tele.get("speed", 0.0))
            btns = tele.get("buttons") or []
            self._tele_vars["buttons"].set(",".join(btns) if btns else "-")
            # ⚠️ 这里以前是 `if abs(angle_norm) > 0.001 or angle_deg:` ——
            # 方向盘正好在正中（0 度）时【条件为假】，于是曲线上的角度标记
            # （那条竖线/红点）永远不画出来，看着就像"没收到数据"。
            # 现在只要收到帧就更新；没数据时才 clear_angle()。
            self.spline_panel.set_current_angle(tele.get("angle_deg", 0.0),
                                                tele.get("angle_norm", 0.0))
            self._update_pedal_row(tele)
            self._update_verify_row(tele)
            # RTUPOUT + LTUPOUT 同按 = 电机服务命令（复位→使能→重设模式）。
            # 边沿触发：两个都按下才发一次，松开重新武装
            _btns = set(tele.get("buttons") or [])
            _combo = "RTUPOUT" in _btns and "LTUPOUT" in _btns
            if _combo and not self._service_armed:
                self._service_armed = True
                self._send_motor_service()
            elif not _combo:
                self._service_armed = False
        else:
            self.spline_panel.clear_angle()
            self._update_pedal_row(None)
            self._update_verify_row(None)

    def _update_verify_row(self, tele):
        """
        "下发校验"那一行：滑条值 vs ESP32 回传的生效值。
        这是对"改了 K_SPRING 没感觉"这类问题的直接回答 —— 有数据就能一眼看出
        到底是"没发出去"还是"发了没生效"还是"固件太旧收不到回读值"。
        """
        try:
            slider = self.param_panel.sliders.get("K_SPRING")
            want = slider.get() if slider else None
            if not tele:
                self._verify_var.set("等收到数据后自动对比（ESP32 每帧回传它正在用的值）")
                self._verify_lbl.config(foreground="gray")
                return
            got = tele.get("esp_k_spring")
            if got is None:
                self._verify_var.set(
                    "⚠️ 收不到回读值（K_SPRING 字段）—— 固件太旧？重新上传 main.py + uart_link.py")
                self._verify_lbl.config(foreground="#c00")
                return
            if want is None:
                self._verify_var.set("ESP32 正在用 K_SPRING=%.4f（没有滑条可比）" % got)
                self._verify_lbl.config(foreground="gray")
                return
            if abs(float(want) - float(got)) < 5e-4:
                self._verify_var.set(
                    "✅ 生效了：滑条 K_SPRING=%.4f = ESP32 正在用的 %.4f"
                    "（MAX_CURRENT=%.2fA）" % (want, got, tele.get("esp_max_current") or 0))
                self._verify_lbl.config(foreground="#0a0")
            else:
                self._verify_var.set(
                    "⚠️ 没生效！滑条 K_SPRING=%.4f，但 ESP32 还在用 %.4f"
                    " —— 串口没通？下发失败？看日志" % (want, got))
                self._verify_lbl.config(foreground="#c00")
        except Exception:
            pass

    def _update_pedal_row(self, tele):
        """
        刷新"脚踏板"那一行：归一化值 + 条形 + 原始 ADC 值。
        没接踏板 / 没数据时显示 "--"，别显示 0.000（那会让人以为"踩到底了"）。
        """
        for key in ("oil", "brake"):
            bar, var = self._pedal_bars[key], self._pedal_vals[key]
            if not tele:
                bar["value"] = 0
                var.set("-")
                continue
            val = tele.get(key)
            raw = tele.get("%s_raw" % key)
            if val is None:
                bar["value"] = 0
                var.set("-")
                continue
            try:
                fval = float(val)
            except (TypeError, ValueError):
                fval = 0.0
            bar["value"] = max(0.0, min(1.0, fval))
            # 原始值才是标定要用的；旧固件没有这两个字段 → raw 是 None，只显示归一化值
            if raw is None:
                var.set("%.3f  (原始值: 无)" % fval)
            else:
                var.set("%.3f  原始 %d" % (fval, raw))

    def refresh_pedal_cal_status(self):
        """
        显示"踏板标定是什么状态"：
          · 已标定 → 显示当前生效的 MIN~MAX（来自 btn_map.txt，其次 pinconfig.py）
          · 没标定 → 明确警告"踩到底到不了 1.000，点🎯踏板标定"
        为什么值得占一行：没标定的时候踏板"能用但不满量程"，
        光看数值是看不出来的（踩到底只有 0.85 也很像正常）。
        """
        try:
            cfg = load_btn_map()
            got = {}
            for k in ("PEDAL_OIL_MIN_RAW", "PEDAL_OIL_MAX_RAW",
                      "PEDAL_BRAKE_MIN_RAW", "PEDAL_BRAKE_MAX_RAW"):
                v = cfg.get(k)
                if v is None:
                    # btn_map.txt 里没写 → 退回 ESP32 的 pinconfig.py 当前值
                    v = self.param_panel._esp_defaults.get(k)
                try:
                    got[k] = int(float(v)) if v not in (None, "") else None
                except (TypeError, ValueError):
                    got[k] = None
            o_ok = None not in (got["PEDAL_OIL_MIN_RAW"], got["PEDAL_OIL_MAX_RAW"])
            b_ok = None not in (got["PEDAL_BRAKE_MIN_RAW"], got["PEDAL_BRAKE_MAX_RAW"])
            if o_ok or b_ok:
                txt = "标定: "
                txt += ("油门 %d~%d" % (got["PEDAL_OIL_MIN_RAW"],
                                        got["PEDAL_OIL_MAX_RAW"])) if o_ok else "油门 未标定"
                txt += "  "
                txt += ("刹车 %d~%d" % (got["PEDAL_BRAKE_MIN_RAW"],
                                        got["PEDAL_BRAKE_MAX_RAW"])) if b_ok else "刹车 未标定"
                if not (o_ok and b_ok):
                    txt += "   ⚠️ 有一路没标定"
                self._pedal_cal_var.set(txt)
            else:
                self._pedal_cal_var.set(
                    "⚠️ 踏板【未标定】—— 踩到底到不了 1.000，点【🎯 踏板标定】走一遍")
        except Exception:
            self._pedal_cal_var.set("")

    def telemetry(self):
        """
        实时数据从哪来（两个来源，优先 Gamepad）：
          1. Gamepad 在跑 → 用它的（数据里还带手柄归一化后的值，包含转向曲线）
          2. 只连了串口（🔌）→ 用串口监听那条（自己按 angle_max/灵敏度算归一化）
          3. 都没连 → 返回 None（界面显示 "-"，曲线上的角度标记消失）
        """
        if self._gp.is_running():
            t = self._gp.get_telemetry()
            if t:
                return t
        if self._monitor is not None:
            return self._monitor.get_telemetry()
        return None

    # ---------- 其它回调 ----------
    def _on_angle_max_changed(self, new_max):
        self.spline_panel.set_angle_max(new_max)
        self.force_panel.set_angle_max(new_max)

    def _on_any_change(self):
        self._update_status("已自动保存 ✓")

    def _reset_spline(self):
        self.spline_panel.reset_to_linear()
        self._update_status("曲线已恢复线性")

    def _update_status(self, msg=None):
        if msg:
            self._status_label.config(text=msg, foreground="#333")
            self.root.after(2500, lambda: self._status_label.config(
                text=self._default_status(), foreground="gray"))
        else:
            self._status_label.config(text=self._default_status(), foreground="gray")

    def _default_status(self):
        xs, _ = self.spline_panel.get_spline_data()
        return ("曲线 %d 点 | %d 个参数 | 改动即写 btn_map.txt"
                % (len(xs), len(self.param_panel.sliders)))

    def _on_close(self):
        if self._gp.is_running():
            if not messagebox.askyesno("确认", "Gamepad 正在运行，先停止再关闭？"):
                return
            self._gp.stop()
        if self._monitor is not None:      # 只连串口的那条连接也要放掉，别占着口
            try:
                self._monitor.drop_connection()
            except Exception:
                pass
            self._monitor = None
        self.root.destroy()


# ============================================================
#  入口
# ============================================================
def main():
    print("=" * 62)
    print("  小米关节电机 力控方向盘 — 配置界面")
    print("=" * 62)
    print("  工作目录 : %s" % SCRIPT_DIR)
    if HAVE_MAPPER:
        print("  手柄脚本 : 已加载 (%s)" % os.path.basename(MAPPER_FILE))
    else:
        print("  ⚠️ 手柄脚本加载失败: %s" % _MAPPER_ERR)
        print("     （界面仍可编辑配置和曲线，但不能启动 Gamepad）")
    print("  配置文件 : %s" % os.path.basename(BTN_MAP_PATH))
    print("  曲线文件 : %s" % os.path.basename(SPLINE_JSON_PATH))
    print("  中文字体 : %s" % (FONT_PICKED or "⚠️ 没找到中文字体，图里中文会变方块"))
    print("=" * 62)
    SteeringConfigGUI()


if __name__ == "__main__":
    main()
