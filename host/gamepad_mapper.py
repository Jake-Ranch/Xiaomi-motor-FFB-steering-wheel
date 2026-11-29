"""
gamepad_mapper.py — ESP32(小米关节电机) 力控方向盘 → Xbox 360 虚拟手柄
=====================================================================
功能（迁自 CNC步进力控方向盘 项目的 PC 端，参数全部换成小米电机的）：

  * 读串口 → 解析 <角度,力矩,实测电流,转速,油门,刹车,[按键名...]> → 虚拟 Xbox 360 手柄
  * 游戏震动 → 归一化后回传 <V,左,右> 驱动方向盘力反馈
  * 按键映射、串口、手感参数全部从同目录 btn_map.txt 读，改完存盘即热重载
  * 样条转向曲线（可选，同目录 spline_curve.json）
  * 串口自动重连（拔插不掉）
  * 键盘兜底模式（--no-serial，没插方向盘也能当手柄用）

与 CNC 版的区别（都是小米电机相关）：
  1. 在线调参的参数名换成小米电机的：K_SPRING / K_DAMPER / MAX_CURRENT / ...
     （CNC 版是 damping_P / big_P / large_P，小米电机端完全不认）
  2. 震动值做了归一化：XInput 原始 0~65535 → 0.0~1.0 再发。
     CNC 版直接发 65535，而小米电机端是按 0~1 乘 VIB_GAIN 的，会一直顶到限幅。
  3. **只下发你在 btn_map.txt 里真正写了的参数**（CNC 版会把全部默认值一发，
     等于悄悄覆盖掉 ESP32 上 pinconfig.py 的设置）
  4. 角度方向不写死，用 angle_invert 配置（CNC 版硬编码了 -angle_raw）
  5. 支持 <T,角度> 直接指定目标角度（真正的游戏力反馈，CNC 协议没有）
"""

import argparse
import ast
import json
import os
import queue
import sys
import threading
import time

# Windows 控制台默认编码可能是 GBK(cp936)，而本脚本要打 emoji。
# 在真实控制台窗口里 Python 会用 UTF-8，但如果输出被重定向/管道
# （比如 IDE 的输出面板、`python x.py > log.txt`），就会 UnicodeEncodeError 直接崩。
# 这里强制 UTF-8 并且遇到不支持的字符就替换，彻底免疫。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
# pythonw 双击启动（bat）时没有控制台，sys.stdout/stderr 是 None ——
# 任何 print 都会 AttributeError。指到空设备，让脚本不依赖控制台。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

try:
    import vgamepad as vg
except ImportError:
    print("缺少依赖 vgamepad。请在命令行执行：")
    print("  python -m pip install vgamepad keyboard pyserial")
    raise SystemExit(1)

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    print("缺少依赖 pyserial。请执行：")
    print("  python -m pip install vgamepad keyboard pyserial")
    raise SystemExit(1)

try:
    import keyboard
except ImportError:
    print("缺少依赖 keyboard。请执行：")
    print("  python -m pip install vgamepad keyboard pyserial")
    raise SystemExit(1)


# ============================================================
#  常量
# ============================================================
# XInput 震动值范围。vgamepad 的震动回调给的是 0~65535 的原始值，
# 而 ESP32 端按 0.0~1.0 解释，所以要归一化。
RUMBLE_MAX = 65535.0

XBOX_BUTTON_LOOKUP = {
    "A":              vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
    "B":              vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
    "X":              vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
    "Y":              vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
    "START":          vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    "BACK":           vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
    "LEFT_THUMB":     vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
    "RIGHT_THUMB":    vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
    "LEFT_SHOULDER":  vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
    "RIGHT_SHOULDER": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
    "DPAD_UP":        vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
    "DPAD_DOWN":      vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
    "DPAD_LEFT":      vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
    "DPAD_RIGHT":     vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
}

# ---- 小米电机可在线调的参数（必须和 ESP32 端 main.py 的 PC_CFG_TUNABLE 白名单一致）----
# 踏板标定已经不再下发：ESP32 只回传原始值，归一化在 PC 端用 btn_map.txt 里的标定值算。
ESP_PARAM_NAMES = (
    "K_SPRING", "K_DAMPER", "K_INT", "INT_LIMIT",
    "DEAD_ZONE_DEG", "MAX_CURRENT", "EMA_ALPHA", "FRICTION_COMP",
    "TARGET_ANGLE_DEG", "MAX_WHEEL_SPEED_DPS", "SPEED_DAMP_GAIN", "DIR_SIGN",
    "VIB_GAIN", "VIB_MAX", "VIB_FORCE", "VIB_THRESHOLD", "VIB_SIGN",
)

# 踏板标定值：由 GUI 的【🎯 踏板标定】向导算出来写进 btn_map.txt（PC 本地配置，
# 每次启动自动读取），不下发 ESP32。MIN/MAX 是"松开/踩到底"的原始值 0~65535。
PEDAL_CAL_KEYS = (
    "PEDAL_OIL_MIN_RAW", "PEDAL_OIL_MAX_RAW",
    "PEDAL_BRAKE_MIN_RAW", "PEDAL_BRAKE_MAX_RAW",
    "PEDAL_OIL_INVERT", "PEDAL_BRAKE_INVERT",
)

# 踏板归一化阈值（用户要求）：raw <= MIN*1.1 → 0（防噪声冒出假刹车）；
# raw >= MAX*0.9 → 1（防噪声吃掉满油门）。中间线性。
PEDAL_LOW_MARGIN = 0.10
PEDAL_HIGH_MARGIN = 0.10

# PC 端原始值低通：用户要求【先不加滤波】→ α=1.0 直通（原始值原样用）。
# 想开滤波就改回 0.35（50Hz 下 ≈0.1s 收敛）。
PEDAL_RAW_EMA = 1.0


def ema(prev, new, alpha=PEDAL_RAW_EMA):
    """指数滑动平均；prev=None 表示第一帧，原样采用"""
    return float(new) if prev is None else prev + alpha * (float(new) - prev)


def normalize_pedal(raw, lo, hi, invert=0):
    """原始值 → 0~1。lo=松开值，hi=踩满值；没标定或量程为 0 返回 0。"""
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

# ---- btn_map.txt 里属于"本地程序配置"的键（不是按键、不是 ESP 参数）----
LOCAL_CONFIG_KEYS = {
    "port", "baudrate",
    "zero_angle_range", "angle_max", "angle_sensitivity", "angle_invert",
    "foot_min", "foot_max",
    "vib_send_interval", "vib_intensity", "shoulder_threshold",
    "target_angle", "auto_port",
}
AXIS_NAMES = {"angle", "oil", "brake"}


# ============================================================
#  Catmull-Rom 样条插值（迁自 CNC 项目）
#  用于转向灵敏度曲线：横轴=方向盘角度(°)，纵轴=手柄输出(-1~1)
# ============================================================
def evaluate_catmull_rom(x, control_xs, control_ys):
    """在 Catmull-Rom 样条上求单点 x 对应的 y 值（二分查找，O(log n)）"""
    n = len(control_xs)
    if n < 2:
        return 0.0
    if x <= control_xs[0]:
        return float(control_ys[0])
    if x >= control_xs[-1]:
        return float(control_ys[-1])

    lo, hi = 0, n - 2
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if control_xs[mid] <= x:
            lo = mid
        else:
            hi = mid - 1
    i = lo

    if i == 0:
        p0x, p0y = 2 * control_xs[0] - control_xs[1], 2 * control_ys[0] - control_ys[1]
    else:
        p0x, p0y = control_xs[i - 1], control_ys[i - 1]
    p1x, p1y = control_xs[i], control_ys[i]
    p2x, p2y = control_xs[i + 1], control_ys[i + 1]
    if i == n - 2:
        p3x, p3y = 2 * control_xs[-1] - control_xs[-2], 2 * control_ys[-1] - control_ys[-2]
    else:
        p3x, p3y = control_xs[i + 2], control_ys[i + 2]

    t = (x - p1x) / (p2x - p1x) if p2x != p1x else 0.0
    t2, t3 = t * t, t * t * t
    return float(0.5 * ((2 * p1y)
                        + (-p0y + p2y) * t
                        + (2 * p0y - 5 * p1y + 4 * p2y - p3y) * t2
                        + (-p0y + 3 * p1y - 3 * p2y + p3y) * t3))


# ============================================================
#  配置加载
# ============================================================
def load_config(filepath):
    """
    从 btn_map.txt 读取配置。格式: 键 = 值（# 开头是注释）

    返回 (config, axis_map, btn_map, esp_params, esp_params_present)
      config             : {'port': 'COM5', ...}  本地程序配置
      axis_map           : {'angle': 'LEFT_JOYSTICK_X', ...}
      btn_map            : {'RY': <XUSB_GAMEPAD_Y>, ...}  None = 不映射
      esp_params         : {'K_SPRING': 0.05, ...}  要下发给 ESP32 的
      esp_params_present : 真正在文件里写了的参数名集合
                           —— 只有这些会被下发，避免覆盖 pinconfig.py
    """
    config, axis_map, btn_map = {}, {}, {}
    esp_params, esp_params_present = {}, set()

    if not os.path.exists(filepath):
        print("⚠️ 配置文件不存在: %s" % filepath)
        return config, axis_map, btn_map, esp_params, esp_params_present

    # encoding="utf-8-sig"：自动吃掉开头的 UTF-8 BOM。
    # 有些编辑器/PowerShell 存盘会加 BOM，那样第一行的 '#' 会变成 '\ufeff#'，
    # 于是注释不再被识别，还会冒出一个莫名其妙的"未知按钮 '\ufeff#'"警告。
    with open(filepath, "r", encoding="utf-8-sig") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if not key or not value:
                continue

            if key in LOCAL_CONFIG_KEYS:
                config[key] = value
            elif key in PEDAL_CAL_KEYS:
                try:
                    config[key] = float(value)
                except ValueError:
                    print("⚠️ 第%d行: %s 的值 '%s' 不是数字，已跳过" % (line_num, key, value))
            elif key in AXIS_NAMES:
                axis_map[key] = value
            elif key in ESP_PARAM_NAMES:
                try:
                    esp_params[key] = float(value)
                    esp_params_present.add(key)
                except ValueError:
                    print("⚠️ 第%d行: %s 的值 '%s' 不是数字，已跳过" % (line_num, key, value))
            else:
                # 剩下的都当按键映射：键=ESP32 的按键名，值=Xbox 键名
                xbox_btn = XBOX_BUTTON_LOOKUP.get(value.upper())
                if xbox_btn is None and value.upper() not in ("NONE", ""):
                    print("⚠️ 第%d行: 未知按钮 '%s' (按键=%s)，已跳过。"
                          "可用名: %s" % (line_num, value, key,
                                          "/".join(sorted(XBOX_BUTTON_LOOKUP))))
                btn_map[key] = xbox_btn

    return config, axis_map, btn_map, esp_params, esp_params_present


# ============================================================
#  串口自动扫描
# ============================================================
# 要排除的串口特征：蓝牙虚拟串口（COM3/COM4 那种）永远不是我们的数据口。
# 用"特征词 + hwid"判断，不按 COM 号硬编码 —— 端口号会变。
EXCLUDE_PORT_KEYWORDS = ("蓝牙", "bluetooth", "bthenum", "bthmodem")

# 目标串口名里包含这个（大小写不敏感）。
# 你的 USB-TTL 是 CH340，设备名形如 "USB-SERIAL CH340 (COM5)"。
TARGET_PORT_KEYWORD = "CH340"


def _port_text(p):
    """把一个串口条目的所有可读字段拼起来，方便统一做关键字匹配"""
    return " ".join(str(x) for x in
                    (p.device, p.description, p.manufacturer, p.product, p.hwid)
                    if x)


def _looks_like_bluetooth(p):
    return any(k in _port_text(p).lower() for k in EXCLUDE_PORT_KEYWORDS)


def find_target_ports(keyword=TARGET_PORT_KEYWORD):
    """
    扫描串口，返回名字里含 keyword 的口（默认 CH340），并跳过蓝牙。
    :return: [(device, description), ...]  例如 [('COM5', 'USB-SERIAL CH340 (COM5)')]
    """
    out = []
    kw = keyword.lower()
    for p in serial.tools.list_ports.comports():
        if _looks_like_bluetooth(p):
            continue
        if kw in _port_text(p).lower():
            out.append((p.device, p.description or ""))
    return out


def autodetect_port(prefer=None, keyword=TARGET_PORT_KEYWORD, verbose=True):
    """
    自动找一个能用的串口：
      1) 如果 prefer（配置里写的端口）存在、而且名字里有 keyword（或是唯一非蓝牙口），就用它
      2) 否则扫描所有含 keyword 的口，取第一个
      3) 再不行，退而求其次：取唯一一个非蓝牙口

    :return: (device, description, 说明文字) ；找不到返回 (None, None, 原因)
    """
    try:
        ports = list(serial.tools.list_ports.comports())
    except Exception as e:
        return None, None, "枚举串口失败: %s" % e

    # 先列出候选，方便排查
    cands = find_target_ports(keyword)
    if verbose:
        print("  🔎 串口扫描（找名字含 '%s' 的口，跳过蓝牙）:" % keyword)
        for p in ports:
            tag = ""
            if _looks_like_bluetooth(p):
                tag = "  ← 蓝牙，跳过"
            elif keyword.lower() in _port_text(p).lower():
                tag = "  ← ★ 命中"
            print("      %-8s %s%s" % (p.device, p.description or "?", tag))

    # 1) 配置里写的口，如果它确实在候选里，优先用
    if prefer:
        for dev, desc in cands:
            if dev.lower() == str(prefer).lower():
                return dev, desc, "配置里指定的口，且名字含 '%s'" % keyword

    # 2) 取第一个命中的
    if cands:
        if len(cands) > 1:
            return cands[0][0], cands[0][1], \
                "找到 %d 个含 '%s' 的口，用第一个: %s" % (
                    len(cands), keyword, ", ".join(d for d, _ in cands))
        return cands[0][0], cands[0][1], "扫描命中 '含 %s'" % keyword

    # 3) 兜底：唯一一个非蓝牙口
    others = [(p.device, p.description or "") for p in ports if not _looks_like_bluetooth(p)]
    if len(others) == 1:
        return others[0][0], others[0][1], \
            "没有含 '%s' 的口，但只有一个非蓝牙口，就用它" % keyword
    if len(others) > 1:
        return None, None, ("有 %d 个非蓝牙口，但没有一个名字含 '%s': %s —— "
                            "请把 btn_map.txt 的 port 写死成其中一个"
                            % (len(others), keyword,
                               ", ".join("%s(%s)" % (d, s) for d, s in others)))
    return None, None, "一个可用的串口都没找到（插上 USB-TTL 了吗？）"


# 常见会【独占】串口的程序（小写子串匹配）。串口被占用时用来提示"是谁占着"。
SERIAL_HOG_NAMES = (
    "uartassist", "sscom", "thonny", "putty", "xshell", "securecrt", "mobaxterm",
    "comassistant", "commix", "serialportutility", "serialmonitor", "cutecom",
    "teraterm", "hercules", "realterm", "accessport", "minicom", "arduino",
    "vofa", "serialplot", "comdebug", "python", "pythonw",
)


def find_serial_hogs():
    """
    列出当前正在跑的、很可能独占串口的进程（Windows）。
    纯粹为了在"拒绝访问"时告诉用户该关谁。任何异常都吞掉，返回 []。
    :return: [('UartAssist 5.0.2', 41544), ...]
    """
    try:
        import subprocess
    except Exception:
        return []
    try:
        raw = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"],
                                      stderr=subprocess.DEVNULL, timeout=5)
        text = raw.decode("gbk", errors="ignore")
    except Exception:
        return []
    me = os.getpid()
    hits = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) < 2:
            continue
        name = parts[0].strip('"')
        try:
            pid = int(parts[1])
        except ValueError:
            continue
        if pid == me:            # 别把自己列进去
            continue
        low = name.lower()
        if any(h in low for h in SERIAL_HOG_NAMES):
            hits.append((name, pid))
    return hits


# ============================================================
#  ESP32 串口读取器（迁移，含自动重连）
# ============================================================
class ESP32SerialReader(object):
    def __init__(self, port="COM5", baudrate=115200, timeout=0.1,
                 reconnect_interval=3.0, quiet=False, autodetect=False):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.reconnect_interval = reconnect_interval
        self.quiet = quiet
        # True = 每次连接前都重新扫描串口（换 USB 口 / 端口号变了都能自动跟上）
        self.autodetect = autodetect or str(port).strip().upper() in ("AUTO", "", "NONE")
        # True = 配置里写死的口不存在时，允许自动改用扫到的 CH340 口
        self._auto_port_fallback = True
        self.port_desc = ""
        self.ser = None
        self.is_connected = False
        self.read_thread = None
        self.reconnect_thread = None
        self.running = False
        self.data_queue = queue.Queue(maxsize=1000)
        self.last_valid_data_time = 0.0
        self.error_count = 0
        self.max_errors = 10
        self._was_connected = False
        self.last_conn_error = None      # 最近一次连接失败的原因（给状态行显示）
        self._last_conn_err_msg = None   # 去重用：同一个原因不反复刷屏
        self._last_conn_err_time = 0.0
        self.frames_ok = 0               # 成功解析出多少帧（判断"连上了但没数据"）
        self.first_connect_time = 0.0    # 首次连上的时间
        # 最近一帧里的踏板【原始 ADC 值】(oil_raw, brake_raw)。
        # 旧固件（帧里只有 6 个字段）永远是 (None, None) —— 踏板标定向导会据此提示固件太旧。
        self.last_raw = (None, None)
        # 最近一帧里 ESP32【正在生效】的 (K_SPRING, MAX_CURRENT)。
        # 旧固件（<10 字段）永远是 (None, None) —— GUI 会提示"收不到回读值，固件太旧"。
        self.last_applied = (None, None)

    def log(self, msg):
        if not self.quiet:
            print(msg)

    def report_connect_error(self, msg):
        """
        把【真正的原因】打出来 —— 这是最重要的排错信息，所以不受 quiet 影响。
        同一个原因只打一次；换了原因、或过了 15 秒才再打，避免刷屏。
        """
        low = msg.lower()
        is_busy = ("拒绝访问" in msg or "access is denied" in low
                   or "permissionerror" in low or "permission" in low)
        if is_busy:
            hint = ("端口被别的程序独占了。关掉它们就行 —— "
                    "本程序会自动重连，连上之后不用重启")
        elif ("could not open port" in low or "filenotfound" in low
                or "找不到" in msg):
            hint = ("这个端口现在不存在（没插好，或端口号变了）—— "
                    "跑一次 --list-ports 看实际端口号")
        elif "busy" in low:
            hint = "端口忙"
        else:
            hint = ""
        now = time.time()
        if msg != self._last_conn_err_msg or now - self._last_conn_err_time > 15.0:
            self._last_conn_err_msg = msg
            self._last_conn_err_time = now
            print("❌ 打不开串口 %s" % self.port)
            print("   原因: %s" % msg)
            if hint:
                print("   → %s" % hint)
            if is_busy:
                # 直接列出"谁可能占着" —— 省得用户去猜
                hogs = find_serial_hogs()
                if hogs:
                    print("   🔎 下面这些正在运行的程序很可能占着串口，关掉试试:")
                    for nm, pid in hogs[:8]:
                        print("        PID %-7d %s" % (pid, nm))
                else:
                    print("   🔎 没找到明显的串口工具进程；检查一下 Thonny / 串口助手")
        self.last_conn_error = msg

    def drop_connection(self):
        """
        断开，并且把端口句柄【真正关掉】。
        只把 is_connected 设成 False 是不够的：句柄还开着的话本进程会一直占着端口，
        自己重连不上，也会挡住 Thonny —— 这正是"一直等待"的成因之一。
        """
        self.is_connected = False
        try:
            if self.ser and self.ser.is_open:
                self.ser.close()
        except Exception:
            pass

    @staticmethod
    def find_esp32_ports():
        """名字里含 CH340 的串口（跳过蓝牙）。返回 ['COM5', ...]"""
        return [dev for dev, _ in find_target_ports()]

    def _resolve_port(self):
        """
        决定这次要用哪个口。
        - autodetect=True（或配置里写 port = AUTO）：每次连接前重新扫描
        - 否则：用配置里的口；它不存在时也扫一次兜底
        返回 True 表示拿到了可用的 self.port。
        """
        if self.autodetect:
            dev, desc, why = autodetect_port(prefer=None, verbose=True)
            if dev is None:
                if not self._was_connected:
                    print("  ⚠️ %s" % why)
                return False
            if dev.upper() != str(self.port).upper():
                print("  📍 自动选中 %s  (%s)" % (dev, desc))
            self.port = dev
            self.port_desc = desc
            return True

        # 配置里写死了端口：先看它在不在
        try:
            names = [p.device for p in serial.tools.list_ports.comports()]
        except Exception:
            names = []
        if str(self.port) in names:
            return True

        # 写死的口不在了 —— 扫一次兜底（auto_port=1 才允许改）
        if not self._auto_port_fallback:
            return True     # 交给 connect() 抛"找不到端口"，用户能看到真实原因
        dev, desc, why = autodetect_port(prefer=None, verbose=True)
        if dev is None:
            print("  ⚠️ 配置的 %s 不在了，扫描也没找到: %s" % (self.port, why))
            return False
        print("  ⚙️ 配置的 %s 不在了，自动改用 %s (%s)" % (self.port, dev, desc))
        self.port = dev
        self.port_desc = desc
        return True

    def connect(self):
        try:
            if self.ser and self.ser.is_open:
                self.ser.close()
            if not self._resolve_port():
                self.is_connected = False
                return False
            self.ser = serial.Serial(port=self.port, baudrate=self.baudrate,
                                     timeout=self.timeout)
            if self.ser.is_open:
                self.is_connected = True
                self.last_valid_data_time = time.time()
                if not self.first_connect_time:
                    self.first_connect_time = time.time()
                self.error_count = 0
                self._last_conn_err_msg = None      # 连上了就把错误记录清掉
                self.last_conn_error = None
                self.log("✅ 已连接串口 %s @ %d%s"
                         % (self.port, self.baudrate,
                            "  (%s)" % self.port_desc if self.port_desc else ""))
                return True
        except Exception as e:
            # 注意：这里必须是 Exception 而不是只有 SerialException ——
            # 端口被占用时 pyserial 也可能抛 PermissionError。
            self.is_connected = False
            self.report_connect_error("%s: %s" % (type(e).__name__, e))
        return False

    @staticmethod
    def parse_data(raw_string):
        """
        解析一帧。ESP32 格式（前 6 个字段和 CNC 项目一致，后 2 个是本项目扩展）:
            <角度, 力矩, 实测电流, 转速, 油门, 刹车, [按键名...]>                 ← 旧（6 字段）
            <角度, 力矩, 实测电流, 转速, 油门, 刹车, 油门原始值, 刹车原始值, [按键名...]>
                                                                        ← 新（8 字段）
        返回 (angle, torque, now_curr, speed, oil, brake, buttons) 或 None
        —— 7 元组的老结构不变（调用方不用改）；原始值另外用 parse_raw() 取。

        为什么要兼容两种：ESP32 那边的固件可能是旧版（只发 6 个字段），
        而 PC 端在这里升级了。少认一种就会出现"手柄连上了但数值全不对"这种怪事。
        """
        try:
            raw_string = raw_string.strip()
            if not (raw_string.startswith("<") and raw_string.endswith(">")):
                return None
            content = raw_string[1:-1]
            list_start = content.find("[")
            list_end = content.find("]")

            if list_start == -1 or list_end == -1:
                parts = content.split(",")
                if len(parts) >= 6:
                    return (float(parts[0]), float(parts[1]), float(parts[2]),
                            float(parts[3]), abs(float(parts[4])),
                            abs(float(parts[5])), [])
                return None

            prefix = content[:list_start].strip(",").split(",")
            if len(prefix) < 6:
                return None
            buttons = []
            try:
                buttons = ast.literal_eval(content[list_start:list_end + 1])
                if not isinstance(buttons, list):
                    buttons = []
            except (ValueError, SyntaxError):
                buttons = []
            return (float(prefix[0]), float(prefix[1]), float(prefix[2]),
                    float(prefix[3]), abs(float(prefix[4])), abs(float(prefix[5])),
                    buttons)
        except (ValueError, AttributeError, TypeError):
            return None

    @staticmethod
    def parse_raw(raw_string):
        """
        单独取【原始 ADC 值】（第 7、8 个字段）—— 踏板标定向导要用。
        返回 (oil_raw, brake_raw)；旧固件（只有 6 个字段）或解析不出时返回 (None, None)。
        这样标定向导能明确告诉用户"你的固件太旧，发不出原始值"，
        而不是拿着 0 去算标定、算出一堆废数据。
        """
        try:
            raw_string = raw_string.strip()
            if not (raw_string.startswith("<") and raw_string.endswith(">")):
                return None, None
            content = raw_string[1:-1]
            list_start = content.find("[")
            if list_start >= 0:
                content = content[:list_start]
            parts = content.strip(",").split(",")
            if len(parts) < 8:
                return None, None
            return int(float(parts[6])), int(float(parts[7]))
        except (ValueError, AttributeError, TypeError, IndexError):
            return None, None

    @staticmethod
    def parse_applied(raw_string):
        """
        取【ESP32 正在生效的 K_SPRING / MAX_CURRENT】（第 9、10 个字段）。

        为什么需要这两个：用户在 GUI 里拖了 K_SPRING 滑条，"是不是真的发下去了、
        真的用上了"不能靠 PC 这边猜 —— 可能串口没通、可能被占着、可能固件太旧。
        ESP32 每帧回传它【正在用】的值，GUI 拿它和滑条一对比就知道：
            滑条 0.060 | ESP32 正在用 0.060 → ✅ 生效了
            滑条 0.060 | ESP32 正在用 0.010 → ⚠️ 没生效（串口没通？固件太旧？）
        返回 (k_spring, max_current)；旧固件（<10 个字段）返回 (None, None)。
        """
        try:
            raw_string = raw_string.strip()
            if not (raw_string.startswith("<") and raw_string.endswith(">")):
                return None, None
            content = raw_string[1:-1]
            list_start = content.find("[")
            if list_start >= 0:
                content = content[:list_start]
            parts = content.strip(",").split(",")
            if len(parts) < 10:
                return None, None
            return float(parts[8]), float(parts[9])
        except (ValueError, AttributeError, TypeError, IndexError):
            return None, None

    def read_serial_data(self):
        while self.running:
            try:
                if not self.is_connected or not self.ser or not self.ser.is_open:
                    time.sleep(0.1)
                    continue
                # 一次性把缓冲里的整行都读掉，避免积压导致转向延迟
                drained = 0
                while self.ser.in_waiting > 0 and drained < 20:
                    drained += 1
                    try:
                        raw = self.ser.readline().decode("utf-8", errors="ignore")
                    except (serial.SerialException, UnicodeDecodeError):
                        self.error_count += 1
                        break
                    if not raw:
                        continue
                    parsed = self.parse_data(raw)
                    if parsed:
                        # 顺带记下这一帧的扩展字段：
                        #   第 7、8 字段 = 踏板【原始 ADC 值】（标定向导用）
                        #   第 9、10 字段 = ESP32【正在生效】的 K_SPRING/MAX_CURRENT
                        #                   （GUI 用它校验"滑条改了到底生效了没有"）
                        # 旧固件没有这些字段时是 (None, None)，界面会提示固件太旧。
                        self.last_raw = self.parse_raw(raw)
                        self.last_applied = self.parse_applied(raw)
                        self.frames_ok += 1
                        if self.data_queue.full():
                            try:
                                self.data_queue.get_nowait()   # 丢最旧的，保实时
                            except queue.Empty:
                                pass
                        self.data_queue.put((time.time(), parsed))
                        self.last_valid_data_time = time.time()
                        self.error_count = 0
                if self.error_count >= self.max_errors:
                    self.log("⚠️ 串口错误太多，尝试重连")
                    self.drop_connection()      # 必须真正关句柄，否则占着端口重连不上
                if (self.is_connected and self.last_valid_data_time
                        and time.time() - self.last_valid_data_time > 5.0):
                    self.log("⚠️ 5 秒没收到数据，可能断开了")
                    self.drop_connection()
                time.sleep(0.001)
            except Exception as e:
                self.log("⚠️ 读取线程异常: %s" % e)
                time.sleep(0.5)

    def reconnect_loop(self):
        while self.running:
            if not self.is_connected:
                if self.connect():
                    self._was_connected = True
                else:
                    if self._was_connected:
                        self.log("   将在 %.0f 秒后重试..." % self.reconnect_interval)
                        self._was_connected = False
                    time.sleep(self.reconnect_interval)
                    continue
            time.sleep(0.5)

    def start(self):
        self.running = True
        self.read_thread = threading.Thread(target=self.read_serial_data, daemon=True)
        self.reconnect_thread = threading.Thread(target=self.reconnect_loop, daemon=True)
        self.read_thread.start()
        self.reconnect_thread.start()

    def stop(self):
        self.running = False
        for t in (self.read_thread, self.reconnect_thread):
            if t and t.is_alive():
                t.join(timeout=2.0)
        self.drop_connection()     # 退出时释放端口，别挡着 Thonny

    def get_data(self, block=False):
        try:
            if block:
                return self.data_queue.get(block=True, timeout=0.5)
            if not self.data_queue.empty():
                return self.data_queue.get_nowait()
        except queue.Empty:
            pass
        return None

    def write_line(self, text):
        """发一行给 ESP32。失败返回 False，不抛异常"""
        try:
            if self.ser and self.ser.is_open:
                self.ser.write(text.encode("utf-8"))
                return True
        except Exception:
            pass
        return False


# ============================================================
#  方向盘 → 虚拟手柄
# ============================================================
class XiaomiWheelGamepad(object):

    KB_BTN_MAP = {
        "a": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
        "b": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
        "x": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
        "y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
        "r": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
        "v": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
        "s": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    }

    def _out(self, msg):
        """常规信息输出。silent=True（GUI 内嵌运行）时静默；错误/警告仍走 print 保持可见"""
        if not self._silent:
            print(msg)

    def __init__(self, use_serial=True, map_file=None, silent=False):
        """
        :param silent: True = 不往控制台打状态行（给 GUI 内嵌运行时用，避免刷屏）。
                       注意：所有的 print 都会被这个方法包住，所以设置后控制台很干净。
        """
        self.gp = vg.VX360Gamepad()
        self.use_serial = use_serial
        self._silent = silent
        self._stopping = False

        if map_file is None:
            map_file = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "btn_map.txt")
        self._map_file = map_file
        self._spline_json_path = os.path.join(os.path.dirname(map_file),
                                              "spline_curve.json")
        self._config_mtime = 0.0
        self._spline_json_mtime = 0.0
        self._spline_xs = None
        self._spline_ys = None
        self._use_spline = False

        (self._config, self._axis_map, self._esp32_btn_map,
         self._esp_params, self._esp_params_present) = load_config(map_file)
        if os.path.exists(map_file):
            self._config_mtime = os.path.getmtime(map_file)
        self._load_spline()
        self._apply_config(self._config)

        # ---- 线程安全状态 ----
        self._lock = threading.Lock()
        self._keys = {k: False for k in self.KB_BTN_MAP}
        self._keys.update({"i": False, "k": False, "j": False, "l": False})
        self._serial_angle = 0.0       # 归一化后的手柄值 -1~1
        self._serial_angle_deg = 0.0   # 原始角度(度)
        self._serial_oil = 0.0
        self._serial_break = 0.0
        self._serial_oil_raw = None     # 原始 ADC 值 0~65535（踏板标定向导用）
        self._serial_brake_raw = None
        self._pedal_ema_oil = None      # PC 端低通后的原始值（ESP32 只发裸值）
        self._pedal_ema_brake = None
        self._serial_k_spring = None   # ESP32 回传的"正在生效"参数（下发校验用）
        self._serial_max_current = None
        self._serial_torque = 0.0      # 我们要求 ESP32 出的力矩(A)
        self._serial_curr = 0.0        # 电机实测电流(A)
        self._serial_speed = 0.0       # 转速(度/秒)
        self._serial_buttons = []

        self._stop_event = threading.Event()
        self._vib_queue = queue.Queue(maxsize=200)
        self._vib_send_count = 0
        self._vib_resend_count = 0
        self._last_vib_send_time = 0.0
        self._last_vib_total = 0.0
        self._callback_count = 0
        self._last_print_time = 0.0
        self._last_config_check_time = 0.0
        self._last_reconnect_hint = 0.0
        self._cfg_sent = False       # 连上串口后补发一次参数用

        self.reader = None
        if self.use_serial:
            # autodetect = 配置里 port 写成 AUTO（或 auto_port 开启时端口找不到）
            # 每次连接前都会重新扫描"名字含 CH340 的口，跳过蓝牙"
            self.reader = ESP32SerialReader(
                port=self._serial_port, baudrate=self._serial_baudrate,
                reconnect_interval=3.0, quiet=True,
                autodetect=self._port_is_auto)
            self.reader._auto_port_fallback = self._auto_port

        self.gp.register_notification(self._on_vibrate)

    # ---------------- 配置 ----------------
    def _apply_config(self, cfg):
        """从 config 字典取本地程序参数（缺失就用默认值）"""
        port = str(cfg.get("port", "COM7")).strip()
        # port = AUTO  (或空)  -> 每次连接前自动扫描 CH340 口
        self._port_is_auto = port.upper() in ("AUTO", "", "NONE", "?")
        self._serial_port = "AUTO" if self._port_is_auto else port
        self._serial_baudrate = int(cfg.get("baudrate", "115200"))
        self._zero_angle_range = float(cfg.get("zero_angle_range", "0"))
        self._angle_max = float(cfg.get("angle_max", "110"))
        self._angle_sensitivity = float(cfg.get("angle_sensitivity", "1.0"))
        self._angle_invert = str(cfg.get("angle_invert", "0")).lower() in ("1", "true", "yes")
        # 踏板标定（PC 本地，btn_map.txt）：松开/踩满原始值 0~65535 + 方向
        self._pedal_oil_min = cfg.get("PEDAL_OIL_MIN_RAW")
        self._pedal_oil_max = cfg.get("PEDAL_OIL_MAX_RAW")
        self._pedal_brake_min = cfg.get("PEDAL_BRAKE_MIN_RAW")
        self._pedal_brake_max = cfg.get("PEDAL_BRAKE_MAX_RAW")
        self._pedal_oil_invert = str(cfg.get("PEDAL_OIL_INVERT", "0")).lower() in ("1", "true", "yes")
        self._pedal_brake_invert = str(cfg.get("PEDAL_BRAKE_INVERT", "0")).lower() in ("1", "true", "yes")
        self._vib_send_interval = float(cfg.get("vib_send_interval", "0.01"))
        self._vib_intensity = float(cfg.get("vib_intensity", "1.0"))
        self._shoulder_threshold = float(cfg.get("shoulder_threshold", "0.1"))
        # 目标角度：只有写了才下发（不写就不动 ESP32 上的设置）
        self._target_angle = cfg.get("target_angle")
        # 配置的口不存在时，是否自动改用扫到的 USB-TTL 口（默认开）
        self._auto_port = str(cfg.get("auto_port", "1")).lower() not in ("0", "false", "no")

    def _load_spline(self):
        self._use_spline = False
        self._spline_xs = self._spline_ys = None
        if not os.path.exists(self._spline_json_path):
            return
        try:
            with open(self._spline_json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            pts = data.get("control_points", [])
            if len(pts) >= 2:
                xs = [float(p[0]) for p in pts]
                ys = [float(p[1]) for p in pts]
                if all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)):
                    self._spline_xs, self._spline_ys = xs, ys
                    self._use_spline = True
                    self._spline_json_mtime = os.path.getmtime(self._spline_json_path)
        except Exception as e:
            print("⚠️ 样条曲线加载失败，回退线性模式: %s" % e)

    def _reload_config_if_changed(self):
        try:
            if not os.path.exists(self._map_file):
                return
            mtime = os.path.getmtime(self._map_file)
            if mtime == self._config_mtime:
                return
            self._config_mtime = mtime
        except OSError:
            return

        old_params = dict(self._esp_params)
        old_target = self._target_angle
        (self._config, self._axis_map, self._esp32_btn_map,
         self._esp_params, self._esp_params_present) = load_config(self._map_file)
        self._apply_config(self._config)
        if self.reader:
            # 热重载也要同步"自动扫描"相关设置（可能刚从 COM5 改成了 AUTO）
            self.reader.autodetect = self._port_is_auto
            self.reader._auto_port_fallback = self._auto_port
            if not self._port_is_auto:
                self.reader.port = self._serial_port
            self.reader.baudrate = self._serial_baudrate
        self._out("🔄 btn_map.txt 已变化，配置已热重载")
        changed = [k for k in self._esp_params_present
                   if old_params.get(k) != self._esp_params.get(k)]
        if changed or self._target_angle != old_target:
            self._send_esp_config()

    # ---------------- 震动回调 ----------------
    def _on_vibrate(self, client, target, large_motor, small_motor, led_number, user_data):
        """游戏震动事件 → 入队（XInput 原始值 0~65535）"""
        self._callback_count += 1
        try:
            self._vib_queue.put_nowait((large_motor, small_motor))
        except queue.Full:
            pass
        total = large_motor + small_motor
        if total > 0 and self._last_vib_total == 0:
            self._out("💥 震动开始 | 左:%.0f 右:%.0f | 强度:%.0f" % (large_motor, small_motor, total))
        elif total == 0 and self._last_vib_total > 0:
            self._out("🛑 震动结束")
        self._last_vib_total = total

    def _send_vibration(self):
        """
        把队列里的震动发给 ESP32。
        关键：XInput 原始值 0~65535 要归一化成 0.0~1.0，
        因为 ESP32 端是 vib = (左-右) * VIB_GAIN(A)，按 0~1 设计的。
        """
        if not (self.reader and self.reader.is_connected):
            return
        sent_this_loop = 0
        last_sent = None
        while not self._vib_queue.empty() and sent_this_loop < 2:
            now = time.time()
            if now - self._last_vib_send_time < self._vib_send_interval:
                break
            try:
                left, right = self._vib_queue.get_nowait()
            except queue.Empty:
                break
            if (left, right) == last_sent:
                continue
            L = max(0.0, min(1.0, (left / RUMBLE_MAX) * self._vib_intensity))
            R = max(0.0, min(1.0, (right / RUMBLE_MAX) * self._vib_intensity))
            if self.reader.write_line("<V,%.3f,%.3f>\n" % (L, R)):
                self._last_vib_send_time = now
                last_sent = (left, right)
                self._vib_send_count += 1
                sent_this_loop += 1

    # ---------------- 参数下发 ----------------
    def _send_esp_config(self):
        """
        把 btn_map.txt 里【真正写了】的小米电机参数下发给 ESP32。
        没写的项一律不发，免得把 ESP32 上 pinconfig.py 的设置悄悄覆盖掉。
        """
        if not (self.reader and self.reader.is_connected):
            return
        parts = []
        for k in ESP_PARAM_NAMES:
            if k in self._esp_params_present and k in self._esp_params:
                v = self._esp_params[k]
                parts.append("%s=%g" % (k, v))
        if parts:
            if self.reader.write_line("<CFG," + ",".join(parts) + ">\n"):
                self._vib_resend_count += 1
                self._out("📤 已下发 %d 项参数给 ESP32: %s" % (len(parts), ", ".join(parts)))
                self._out("   （ESP32 会固化到 wheel_cfg.txt，重启也不丢；"
                          "想回到 pinconfig.py 的值用 GUI 的 🗑清除ESP32固化）")
        else:
            self._out("ℹ️ btn_map.txt 里没写小米电机参数，ESP32 继续用 pinconfig.py 的设置")
        # 目标角度单独走 <T,...>
        if self._target_angle not in (None, ""):
            try:
                t = float(self._target_angle)
                if self.reader.write_line("<T,%g>\n" % t):
                    self._out("📤 已下发目标角度 <T,%g>" % t)
            except ValueError:
                print("⚠️ target_angle 的值 '%s' 不是数字，已忽略" % self._target_angle)

    # ---------------- 串口数据 ----------------
    def _process_serial_data(self, packet):
        _ts, data = packet
        angle_raw, torque, now_curr, speed, oil, brake, buttons = data

        if self._angle_invert:              # CNC 版把 -angle_raw 写死了，这里做成配置
            angle_raw = -angle_raw
        if abs(angle_raw) < self._zero_angle_range:
            angle_raw = 0.0

        # 踏板：用【原始 ADC 值 + btn_map.txt 标定】在 PC 端算归一化（ESP32 只发原始值）。
        # 先做 EMA 低通再归一化 —— 裸值噪声大，直接拿来当扳机会一直抖。
        _r = getattr(self.reader, "last_raw", None) if self.reader else None
        if _r and _r[0] is not None:
            self._pedal_ema_oil = ema(self._pedal_ema_oil, _r[0])
        if _r and _r[1] is not None:
            self._pedal_ema_brake = ema(self._pedal_ema_brake, _r[1])
        oil_v = normalize_pedal(self._pedal_ema_oil,
                                self._pedal_oil_min, self._pedal_oil_max,
                                self._pedal_oil_invert)
        brk_v = normalize_pedal(self._pedal_ema_brake,
                                self._pedal_brake_min, self._pedal_brake_max,
                                self._pedal_brake_invert)

        if self._use_spline and self._spline_xs:
            sign = 1.0 if angle_raw >= 0 else -1.0
            mag = evaluate_catmull_rom(abs(angle_raw), self._spline_xs, self._spline_ys)
            angle_norm = sign * min(1.0, mag)
        else:
            angle_norm = min(1.0, max(-1.0, angle_raw / self._angle_max))
            angle_norm = min(1.0, max(-1.0, angle_norm * self._angle_sensitivity))

        with self._lock:
            self._serial_angle = angle_norm
            self._serial_angle_deg = angle_raw
            self._serial_oil = oil_v
            self._serial_break = brk_v
            # 原始值：从 reader 那边拿（没有就保持上一次，别把 None 到处传）
            _r = getattr(self.reader, "last_raw", None) if self.reader else None
            if _r and _r[0] is not None:
                self._serial_oil_raw = _r[0]
                self._serial_brake_raw = _r[1]
            _a = getattr(self.reader, "last_applied", None) if self.reader else None
            if _a and _a[0] is not None:
                self._serial_k_spring = _a[0]
                self._serial_max_current = _a[1]
            self._serial_torque = torque
            self._serial_curr = now_curr
            self._serial_speed = speed
            self._serial_buttons = list(buttons) if buttons else []

    # ---------------- 键盘 hook ----------------
    def _on_key(self, key, pressed):
        with self._lock:
            if key in self._keys:
                self._keys[key] = pressed

    # ---------------- 应用到手柄 ----------------
    def _apply_to_gamepad(self):
        with self._lock:
            k = dict(self._keys)
            angle = self._serial_angle
            oil = self._serial_oil
            brk = self._serial_break
            serial_buttons = list(self._serial_buttons)

        if self.use_serial:
            self.gp.left_joystick_float(x_value_float=angle, y_value_float=0.0)
            self.gp.right_trigger_float(value_float=oil)
            self.gp.left_trigger_float(value_float=brk)
            for val, btn in ((oil, vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER),
                             (brk, vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER)):
                if val > self._shoulder_threshold:
                    self.gp.press_button(button=btn)
                else:
                    self.gp.release_button(button=btn)
        else:
            self.gp.right_trigger_float(value_float=1.0 if k["i"] else 0.0)
            self.gp.left_trigger_float(value_float=1.0 if k["k"] else 0.0)
            steer = (1.0 if k["l"] else 0.0) - (1.0 if k["j"] else 0.0)
            self.gp.left_joystick_float(x_value_float=steer, y_value_float=0.0)

        for btn_key, btn_const in self.KB_BTN_MAP.items():
            if k[btn_key]:
                self.gp.press_button(button=btn_const)
            else:
                self.gp.release_button(button=btn_const)

        if self.use_serial:
            for esp_name, xbox_btn in self._esp32_btn_map.items():
                if xbox_btn is None:
                    continue
                if esp_name in serial_buttons:
                    self.gp.press_button(button=xbox_btn)
                else:
                    self.gp.release_button(button=xbox_btn)

    # ---------------- 状态打印 ----------------
    def _print_status(self):
        now = time.time()
        if now - self._last_print_time < 1.0:
            return
        self._last_print_time = now
        with self._lock:
            angle = self._serial_angle
            adeg = self._serial_angle_deg
            torque = self._serial_torque
            curr = self._serial_curr
            speed = self._serial_speed
            buttons = list(self._serial_buttons)
        if not self.use_serial:
            return
        if not (self.reader and self.reader.is_connected):
            # 断线时每 5 秒提示一次，不要刷屏；顺便把上次失败原因带上
            if now - self._last_reconnect_hint > 5.0:
                self._last_reconnect_hint = now
                # 区分两种完全不同的情况：
                #   A) 端口能打开、收到过帧  -> 只是刚才掉了，正在重连
                #   B) 端口能打开、一帧都没收到过 -> 连错口了！或 ESP32 没在发
                if self.reader and self.reader.frames_ok == 0 and self.reader.first_connect_time:
                    print("⚠️ %s 能打开，但一条有效帧都没收到过！" % self._serial_port)
                    self._out("   这说明：端口通了、但 ESP32 没在往这个口发数据。按顺序查：")
                    self._out("   1) 这个口是接 ESP32 GPIO17(TX)/GPIO16(RX) 的那个转换器吗？")
                    self._out("      —— 如果是 ESP32 板载 USB 口(COM 上的 REPL)，那它只有人话日志，没有 <...> 帧")
                    self._out("   2) 接线方向对不对：ESP32 GPIO17(TX) → 转换器 RX，")
                    self._out("      ESP32 GPIO16(RX) ← 转换器 TX，两边 GND 共地")
                    self._out("      （ESP32 这边用的是 UART2 出厂默认引脚 TX=17/RX=16；")
                    self._out("        接反了就把 pinconfig.py 的 UART_TX/UART_RX 对调）")
                    self._out("   3) pinconfig.py 里 PC_ENABLE 是不是 1？")
                    self._out("   4) ESP32 的 REPL 上有没有 [PC] UART2 初始化失败 的报错？")
                else:
                    err = self.reader.last_conn_error if self.reader else None
                    if err:
                        self._out("⌛ 还在等串口 %s（上次失败: %s）" % (self._serial_port, err))
                    else:
                        self._out("⌛ 等待串口 %s ..." % self._serial_port)
            return
        btn_str = ",".join(buttons) if buttons else "-"
        self._out("🚗 角度:%+7.1f° → 手柄:%+.2f | 力矩:%+.3fA 实测:%+.3fA | 转速:%+6.0f°/s | 按键:[%s]"
              % (adeg, angle, torque, curr, speed, btn_str))

    # ---------------- 启动前先查一次串口 ----------------
    def _preflight_port_check(self):
        """
        启动时先扫一次串口，把问题【当场】说清楚，而不是让用户看着"等待"发呆。
        只做检查，不占端口（检查完立刻关）。
        支持 port = AUTO：自动选名字含 CH340 的口，跳过蓝牙。
        """
        import serial.tools.list_ports as lp

        # ---- AUTO 模式：直接扫描选口 ----
        if self._port_is_auto:
            dev, desc, why = autodetect_port(prefer=None, verbose=True)
            if dev is None:
                print("  ❌ 自动扫描没找到可用的串口: %s" % why)
                self._out("     现在实际有的端口: %s" % ", ".join(
                    "%s(%s)" % (p.device, (p.description or "?")[:28]) for p in lp.comports())
                    or "（一个都没有）")
                return
            self._serial_port = dev
            self.reader.port = dev
            self.reader.port_desc = desc
            self._out("  📍 自动选中 %s  (%s)   —— %s" % (dev, desc, why))
        else:
            # ---- 写死了端口 ----
            avail = []
            for p in lp.comports():
                if p.device.startswith("COM"):
                    avail.append("%s(%s)" % (p.device, (p.description or "?")[:28]))
            target_ok = any(p.device.lower() == self._serial_port.lower()
                            for p in lp.comports())

            self._out("  🔍 检查串口 %s ..." % self._serial_port)
            if not target_ok:
                print("  ❌ 系统里没有 %s 这个端口！" % self._serial_port)
                self._out("     现在实际有的端口: %s" % (", ".join(avail) if avail else "（一个都没有）"))
                others = ESP32SerialReader.find_esp32_ports()
                if others:
                    self._out("     → 名字含 CH340 的是: %s" % ", ".join(others))
                # 自动改用候选口（免得手改 btn_map.txt），但要说清楚改了什么
                if self._auto_port and others:
                    old = self._serial_port
                    self._serial_port = others[0]
                    self.reader.port = others[0]
                    self._out("     ⚙️ auto_port=1，已自动改用 %s（原来是 %s）" % (others[0], old))
                    self._out("     ⚙️ 想固定下来就把 btn_map.txt 的 port 改成 %s" % others[0])
                    self._out("     ⚙️ 想让它每次都自动扫描，就写 port = AUTO")
                else:
                    self._out("     → 把 btn_map.txt 的 port 改成上面某个口，或者写 port = AUTO")
                    return

        # 端口存在，试开一下看能不能拿到
        try:
            s = serial.Serial(self._serial_port, self._serial_baudrate, timeout=0.2)
            s.close()
            self._out("  ✅ %s 可用，开始连接" % self._serial_port)
        except Exception as e:
            print("  ❌ %s 存在，但打不开: %s" % (self._serial_port, e))
            low = str(e).lower()
            if "拒绝访问" in str(e) or "permission" in low or "access is denied" in low:
                self._out("     → 端口被别的程序独占了。最常见的两个元凶：")
                self._out("       1) Thonny 还连着这个口（它的 REPL 会一直占着）→ 关掉 Thonny")
                self._out("       2) 上一次的脚本还没退干净 → 关掉那个窗口，或任务管理器结束 python.exe")
                self._out("     → 也顺便确认一下：这个口是不是 ESP32 板载的那个 USB 口？")
                self._out("       那样的话它是给 REPL/烧录用的，数据链路要用接 GPIO17/16 的那个转换器")
            elif "找不到" in str(e) or "could not open port" in low:
                self._out("     → 端口号对但设备不在，检查 USB 线和接口")

    # ---------------- 主循环 ----------------
    def stop(self):
        """
        从别的线程安全地请求停止（GUI 的"停止"按钮用这个）。
        只是置标志位，真正收尾在 start() 的 finally 里做；重复调用是安全的。
        """
        if self._stopping:
            return
        self._stopping = True
        self._stop_event.set()
        # 立刻把虚拟手柄复位，避免游戏里卡住某个按键
        try:
            self.gp.reset()
        except Exception:
            pass
        self._out("⚫ 已请求停止 Gamepad")

    def is_running(self):
        """主循环还在跑吗（GUI 用）"""
        return not self._stop_event.is_set()

    def get_telemetry(self):
        """
        给 GUI 读的一整包实时数据（线程安全）。
        返回 dict: angle_norm / angle_deg / torque / current / speed / buttons / online
                   oil / brake                 ← 归一化后的 0~1
                   oil_raw / brake_raw         ← 原始 ADC 值 0~65535（踏板标定向导要用）
        """
        with self._lock:
            d = {
                "angle_norm": self._serial_angle,
                "angle_deg": self._serial_angle_deg,
                "torque": self._serial_torque,
                "current": self._serial_curr,
                "speed": self._serial_speed,
                "buttons": list(self._serial_buttons),
                "oil": self._serial_oil,
                "brake": self._serial_break,
                "oil_raw": self._serial_oil_raw,
                "brake_raw": self._serial_brake_raw,
                "esp_k_spring": self._serial_k_spring,
                "esp_max_current": self._serial_max_current,
            }
        d["online"] = bool(self.reader and self.reader.is_connected)
        d["frames"] = self.reader.frames_ok if self.reader else 0
        d["port"] = self.reader.port if self.reader else ""
        return d

    def start(self):
        self._stop_event.clear()
        self._stopping = False
        W = 66
        self._out("=" * W)
        self._out("  小米关节电机 力控方向盘 → Xbox 360 虚拟手柄")
        self._out("=" * W)
        if self.use_serial:
            self._out("  📡 串口: %s @ %d bps" % (self._serial_port, self._serial_baudrate))
            if self._use_spline:
                self._out("  📈 转向曲线: 样条模式 (%d 控制点, 0~%.0f°)"
                      % (len(self._spline_xs), self._spline_xs[-1]))
            else:
                self._out("  🔧 死区:±%g° | 最大转角:%g° | 灵敏度:×%g | 反向:%s"
                      % (self._zero_angle_range, self._angle_max,
                         self._angle_sensitivity, "是" if self._angle_invert else "否"))
            self._out("  🔧 震动间隔:%.3fs | 强度:×%.2f" % (self._vib_send_interval, self._vib_intensity))
            self._out("  📳 震动回传格式 <V,左,右>（已归一化到 0~1）")
            self._out("-" * W)
            self._out("  📋 按键映射（来自 btn_map.txt）:")
            for k, v in self._axis_map.items():
                self._out("      [%s] → %s" % (k, v))
            shown = 0
            for k, v in self._esp32_btn_map.items():
                nm = "未映射(NONE)" if v is None else \
                    next((n for n, c in XBOX_BUTTON_LOOKUP.items() if c is v), "?")
                self._out("      %-9s → %s" % (k, nm))
                shown += 1
            if shown == 0:
                self._out("      （空！btn_map.txt 里没有任何按键映射）")
            self._out("-" * W)
            self._out("  📋 小米电机参数（只有这里列出的才会下发给 ESP32）:")
            if self._esp_params_present:
                for k in ESP_PARAM_NAMES:
                    if k in self._esp_params_present:
                        self._out("      %-20s = %g" % (k, self._esp_params[k]))
            else:
                self._out("      （无 —— ESP32 继续用 pinconfig.py 的设置）")
            if self._target_angle not in (None, ""):
                self._out("  🎯 目标角度: %s 度（会下发 <T,%s>）" % (self._target_angle, self._target_angle))
            self._out("=" * W)

        if self.use_serial:
            self._preflight_port_check()
            self.reader.start()
            time.sleep(0.5)
            self._send_esp_config()
        for key in self._keys:
            keyboard.on_press_key(key, lambda e, kk=key: self._on_key(kk, True), suppress=False)
            keyboard.on_release_key(key, lambda e, kk=key: self._on_key(kk, False), suppress=False)

        self._out("\n  键盘兜底: 油门[i] 刹车[k] 左转[j] 右转[l]")
        self._out("  按键: A[a] B[b] X[x] Y[y] LB[v] RB[r] Start[s]")
        self._out("  ▶ 按 [F8] 退出\n")

        try:
            while not self._stop_event.is_set():
                now = time.time()
                if now - self._last_config_check_time > 0.5:
                    self._last_config_check_time = now
                    self._reload_config_if_changed()

                if self.use_serial and self.reader:
                    pkt = self.reader.get_data(block=False)
                    if pkt:
                        self._process_serial_data(pkt)
                    # 断线重连后补发一次参数（ESP32 可能刚重启）
                    if self.reader.is_connected and not self._cfg_sent:
                        self._cfg_sent = True
                        self._send_esp_config()
                    elif not self.reader.is_connected:
                        self._cfg_sent = False

                self._apply_to_gamepad()
                self.gp.update()

                if self.use_serial:
                    self._send_vibration()

                self._print_status()
                time.sleep(0.005)     # 200Hz

                if keyboard.is_pressed("f8"):
                    break
        except KeyboardInterrupt:
            pass
        finally:
            self._out("\n👋 正在退出...")
            if self.reader:
                self.reader.stop()
            try:
                keyboard.unhook_all()
            except Exception:
                pass
            try:
                self.gp.unregister_notification()
                self.gp.reset()
            except Exception:
                pass
            self._out("✅ 已退出")


# ============================================================
#  入口
# ============================================================
def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_map = os.path.join(here, "btn_map.txt")

    parser = argparse.ArgumentParser(
        description="ESP32(小米关节电机) 方向盘 → Xbox 360 虚拟手柄")
    parser.add_argument("--config", default=default_map,
                        help="配置文件路径 (默认: 同目录 btn_map.txt)")
    parser.add_argument("--no-serial", action="store_true",
                        help="纯键盘模式（不连方向盘，插上就能先测游戏认不认手柄）")
    parser.add_argument("--port", default=None, help="覆盖配置里的串口号，如 COM7")
    parser.add_argument("--baudrate", type=int, default=None, help="覆盖配置里的波特率")
    parser.add_argument("--list-ports", action="store_true", help="列出所有串口后退出")
    args = parser.parse_args()

    if args.list_ports:
        print("可用串口:")
        for p in serial.tools.list_ports.comports():
            print("   %-8s %s" % (p.device, p.description))
        ports = ESP32SerialReader.find_esp32_ports()
        if ports:
            print("\n看着像 USB-TTL/ESP32 的: %s" % ", ".join(ports))
        return

    mapper = XiaomiWheelGamepad(use_serial=not args.no_serial, map_file=args.config)
    if args.port:
        mapper._serial_port = args.port
        if mapper.reader:
            mapper.reader.port = args.port
    if args.baudrate:
        mapper._serial_baudrate = args.baudrate
        if mapper.reader:
            mapper.reader.baudrate = args.baudrate

    mapper.start()


if __name__ == "__main__":
    main()
