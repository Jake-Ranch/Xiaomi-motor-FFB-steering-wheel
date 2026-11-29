"""小米关节电机 力控方向盘：弹簧+阻尼自动回中 + PC 通讯（协议见 docs/protocol.md，调参见 docs/tuning.md）"""
try:                       # MicroPython >= 1.20 exposes CAN as machine.CAN
    from machine import CAN
except ImportError:        # older esp32 builds only have esp32.CAN
    from esp32 import CAN
import time
import gc

_RUN_FLAG = "_MAIN_RUNNING"


def _mem_free():
    gc.collect()
    try:
        return gc.mem_free()
    except AttributeError:
        return None


def _kb(n):
    return "未知" if n is None else ("%d 字节(%.1fKB)" % (n, n / 1024.0))


_MEM0 = _mem_free()
print("[内存] main.py 编译完之后可用堆: %s" % _kb(_MEM0))

import pinconfig

_DOUBLE_RUN = bool(getattr(pinconfig, _RUN_FLAG, False))

if _DOUBLE_RUN:
    print("")
    print("[启动] !!! 已经有一份 main.py 在运行了，这次【不启动】")
    print("[启动] 两份同时跑 = 内存翻倍(MemoryError) + CAN 抢总线 + UART2 抢串口")
    print("[启动] 请：Ctrl-C 停掉旧的那份 → Ctrl-D 软复位 → 它自己会跑起来")
    print("")


def _log_mem(tag):
    print("[内存] %s: 可用 %s" % (tag, _kb(_mem_free())))


if _DOUBLE_RUN:
    FootPedal = None
    _PEDAL_IMPORT_ERR = "重复运行，本次没导入（按 Ctrl-D 复位后重试）"
else:
    try:
        from foot_pedal import FootPedal
        _PEDAL_IMPORT_ERR = None
    except Exception as _e:
        FootPedal = None
        _PEDAL_IMPORT_ERR = "%s: %s" % (type(_e).__name__, _e)
_log_mem("import foot_pedal 之后")
if FootPedal is not None:
    _fp_left = _mem_free()
    if _fp_left is not None and _fp_left < 40000:
        print("[内存] !!! import foot_pedal 之后只剩 %s —— 正常应剩 ~50KB" % _kb(_fp_left))
        print("[内存]     板子上的 foot_pedal.py 多半不是本项目版本（大了好几倍）")
        print("[内存]     请删掉板子上的 pedal_init.py / pedal_cal.py（如果在），")
        print("[内存]     并重新上传本项目最新的 foot_pedal.py，然后 Ctrl-D 软复位")

if _DOUBLE_RUN:
    status_led = None
else:
    import status_led
_log_mem("import status_led 之后")

from xiaomi_motor import (XiaomiMotor, P_CONTROL_MODE, MODE_OPEN_LOOP_CURRENT,
                          STATE_NAMES, P_CURRENT_LIMIT, error_names)
_log_mem("import xiaomi_motor 之后")
from wheel_buttons import WheelButtons, BUTTON_MAP, BUTTON_MAP_SOURCE
_log_mem("import wheel_buttons(+pcf8575) 之后")
from uart_link import PcLink, build_frame
_log_mem("import uart_link 之后")
import uart_link
UL_API_OK = getattr(uart_link, "FRAME_API", 0) >= 3
from cfg_store import load_persisted, save_persisted, clear_persisted
_log_mem("import cfg_store 之后")

if not _DOUBLE_RUN:
    setattr(pinconfig, _RUN_FLAG, True)

print("[内存] 所有 import 之后可用堆: %s" % _kb(_mem_free()))

_DEFAULTS = {
    "CAN_ID": 0, "CAN_TX": 15, "CAN_RX": 13, "CAN_BAUD": 1000000, "MOTOR_ID": 1,
    "MOTOR_CURRENT_LIMIT": 10.0,
    "I2C_SCL": 23, "I2C_SDA": 22, "PCF_ADDR": None, "PCF_FREQ": 400000,
    "USE_MODE": 1, "USE_SYNC": 0, "PRINT_CURRENT": 1,
    "TARGET_ANGLE_DEG": 0.0, "DIR_SIGN": 1,
    # 这里的兜底值必须和 pinconfig.py 的出厂值一致：0.010（早期写成 0.10，
    # 只在 pinconfig.py 漏写 K_SPRING 时才会生效，但会让手感突然硬 10 倍）
    "K_SPRING": 0.010, "K_DAMPER": 0.0010, "K_INT": 0.0, "INT_LIMIT": 200.0,
    "DEAD_ZONE_DEG": 1.0, "MAX_CURRENT": 3.0, "EMA_ALPHA": 0.5, "FRICTION_COMP": 0.0,
    "MAX_WHEEL_SPEED_DPS": 600.0, "SPEED_DAMP_GAIN": 0.010, "SOFT_START_MS": 1500,
    "ZERO_RAD_MANUAL": None, "ZERO_SAMPLE_N": 20,
    "READ_TIMEOUT_MS": 20, "PRINT_INTERVAL_MS": 100,
    "PC_ENABLE": 1, "UART_ID": 2, "UART_TX": 17, "UART_RX": 16, "UART_BAUD": 115200,
    "PC_SEND_INTERVAL_MS": 20, "REPL_PRINT": 1, "BUTTON_POLL_MS": 5,
    "VIB_GAIN": 1.5, "VIB_MAX": 2.0, "VIB_TIMEOUT_MS": 200,
    "PC_TARGET_TIMEOUT_MS": 0, "PC_CFG_ACCEPT": 1,
    "PC_CFG_FILE": "wheel_cfg.txt", "PC_CFG_PERSIST": 1,
    "PEDAL_ENABLE": 1, "PEDAL_OIL_PIN": 34, "PEDAL_BRAKE_PIN": 35,
    "LED_ENABLE": 1, "LED_MODE": "gpio", "LED_PIN": 2, "LED_ACTIVE_LOW": 0,
    "LED_COUNT": 1, "LED_BRIGHTNESS": 16,
    "ADS_ENABLE": 0, "ADS_ADDRESS": 0x48, "ADS_CH_OIL": 2, "ADS_CH_BRAKE": 3,
    "VIB_MODE": "kick", "VIB_FORCE": 1.2, "VIB_THRESHOLD": 0.05,
    "VIB_RAMP_MS": 0, "VIB_SIGN": 1,
}

PC_CFG_TUNABLE = ("K_SPRING", "K_DAMPER", "K_INT", "INT_LIMIT", "DEAD_ZONE_DEG",
                  "MAX_CURRENT", "EMA_ALPHA", "FRICTION_COMP", "TARGET_ANGLE_DEG",
                  "MAX_WHEEL_SPEED_DPS", "SPEED_DAMP_GAIN", "DIR_SIGN",
                  "VIB_GAIN", "VIB_MAX", "VIB_FORCE", "VIB_THRESHOLD", "VIB_SIGN")

_MISSING = object()


def _cfg(name):
    v = getattr(pinconfig, name, _MISSING)
    if v is _MISSING:
        print("[配置] 警告: pinconfig.py 里没写 %s，用默认值 %r" % (name, _DEFAULTS[name]))
        return _DEFAULTS[name]
    return v


_KNOWN = set(_DEFAULTS)
_KNOWN.add("pcf_dict")
_typos = []
for _n in dir(pinconfig):
    if _n.startswith("_") or _n in _KNOWN or not _n.isupper():
        continue
    _hint = [k for k in sorted(_KNOWN) if k.startswith(_n) or _n.startswith(k)]
    _typos.append((_n, _hint[0] if _hint else None))
if _typos:
    print("[配置] 警告: pinconfig.py 里有 %d 个名字没被用到（是不是拼错了？）" % len(_typos))
    for _n, _h in _typos:
        print("[配置]   %s%s" % (_n, ("  → 是不是想写 %s ?" % _h) if _h else ""))

CAN_ID = _cfg("CAN_ID")
CAN_TX = _cfg("CAN_TX")
CAN_RX = _cfg("CAN_RX")
CAN_BAUD = _cfg("CAN_BAUD")
MOTOR_ID = _cfg("MOTOR_ID")
MOTOR_CURRENT_LIMIT = _cfg("MOTOR_CURRENT_LIMIT")

I2C_SCL = _cfg("I2C_SCL")
I2C_SDA = _cfg("I2C_SDA")
PCF_ADDR = _cfg("PCF_ADDR")
PCF_FREQ = _cfg("PCF_FREQ")

USE_MODE = _cfg("USE_MODE")
USE_SYNC = _cfg("USE_SYNC")
PRINT_CURRENT = _cfg("PRINT_CURRENT")

TARGET_ANGLE_DEG = _cfg("TARGET_ANGLE_DEG")
DIR_SIGN = _cfg("DIR_SIGN")
K_SPRING = _cfg("K_SPRING")
K_DAMPER = _cfg("K_DAMPER")
K_INT = _cfg("K_INT")
INT_LIMIT = _cfg("INT_LIMIT")
DEAD_ZONE_DEG = _cfg("DEAD_ZONE_DEG")
MAX_CURRENT = _cfg("MAX_CURRENT")
EMA_ALPHA = _cfg("EMA_ALPHA")
FRICTION_COMP = _cfg("FRICTION_COMP")

MAX_WHEEL_SPEED_DPS = _cfg("MAX_WHEEL_SPEED_DPS")
SPEED_DAMP_GAIN = _cfg("SPEED_DAMP_GAIN")
SOFT_START_MS = _cfg("SOFT_START_MS")

ZERO_RAD_MANUAL = _cfg("ZERO_RAD_MANUAL")
ZERO_SAMPLE_N = _cfg("ZERO_SAMPLE_N")
READ_TIMEOUT_MS = _cfg("READ_TIMEOUT_MS")
PRINT_INTERVAL_MS = _cfg("PRINT_INTERVAL_MS")

PC_ENABLE = _cfg("PC_ENABLE")
UART_ID = _cfg("UART_ID")
UART_TX = _cfg("UART_TX")
UART_RX = _cfg("UART_RX")
UART_BAUD = _cfg("UART_BAUD")
PC_SEND_INTERVAL_MS = _cfg("PC_SEND_INTERVAL_MS")
REPL_PRINT = _cfg("REPL_PRINT")
BUTTON_POLL_MS = _cfg("BUTTON_POLL_MS")
VIB_GAIN = _cfg("VIB_GAIN")
VIB_MAX = _cfg("VIB_MAX")
VIB_TIMEOUT_MS = _cfg("VIB_TIMEOUT_MS")
PC_TARGET_TIMEOUT_MS = _cfg("PC_TARGET_TIMEOUT_MS")
PC_CFG_ACCEPT = _cfg("PC_CFG_ACCEPT")
PC_CFG_FILE = _cfg("PC_CFG_FILE")
PC_CFG_PERSIST = _cfg("PC_CFG_PERSIST")

LED_ENABLE = _cfg("LED_ENABLE")
LED_MODE = _cfg("LED_MODE")
LED_PIN = _cfg("LED_PIN")
LED_ACTIVE_LOW = _cfg("LED_ACTIVE_LOW")
LED_COUNT = _cfg("LED_COUNT")
LED_BRIGHTNESS = _cfg("LED_BRIGHTNESS")

ADS_ENABLE = _cfg("ADS_ENABLE")
ADS_ADDRESS = _cfg("ADS_ADDRESS")
ADS_CH_OIL = _cfg("ADS_CH_OIL")
ADS_CH_BRAKE = _cfg("ADS_CH_BRAKE")

PEDAL_ENABLE = _cfg("PEDAL_ENABLE")
PEDAL_OIL_PIN = _cfg("PEDAL_OIL_PIN")
PEDAL_BRAKE_PIN = _cfg("PEDAL_BRAKE_PIN")

PC_BUTTON_RENAME = getattr(pinconfig, "pc_button_rename", None) or {}

VIB_MODE = _cfg("VIB_MODE")
VIB_FORCE = _cfg("VIB_FORCE")
VIB_THRESHOLD = _cfg("VIB_THRESHOLD")
VIB_RAMP_MS = _cfg("VIB_RAMP_MS")
VIB_SIGN = _cfg("VIB_SIGN")

_PERSISTED = load_persisted(PC_CFG_FILE, PC_CFG_TUNABLE) if PC_CFG_PERSIST else {}
if _PERSISTED:
    for _k, _v in _PERSISTED.items():
        if _k in ("DIR_SIGN", "VIB_SIGN"):
            globals()[_k] = 1 if _v >= 0 else -1
        else:
            globals()[_k] = _v
    print("[配置] ★ 已读入固化参数 %s（%d 项，优先级高于 pinconfig.py）: %s"
          % (PC_CFG_FILE, len(_PERSISTED),
             " ".join("%s=%g" % (k, v) for k, v in sorted(_PERSISTED.items()))))
elif PC_CFG_PERSIST:
    print("[配置] 固化文件 %s 不存在 —— 全部用 pinconfig.py 的值（第一次开机正常）"
          % PC_CFG_FILE)

PEDAL_CFG = {
    "oil_pin": PEDAL_OIL_PIN, "brake_pin": PEDAL_BRAKE_PIN,
}

print("[配置] 已从 pinconfig.py 读取 %d 项" % len(_DEFAULTS))
print("[配置] 生效值: MOTOR_ID=%s K_SPRING=%s K_DAMPER=%s MAX_CURRENT=%s DIR_SIGN=%s"
      % (MOTOR_ID, K_SPRING, K_DAMPER, MAX_CURRENT, DIR_SIGN))
if PC_ENABLE:
    print("[配置] 生效值: PC通讯=开 UART%s TX=%s RX=%s %sbps 发帧=%sms 震动=%s 固化=%s"
          % (UART_ID, UART_TX, UART_RX, UART_BAUD, PC_SEND_INTERVAL_MS, VIB_MODE,
             (PC_CFG_FILE if PC_CFG_PERSIST else "关")))
else:
    print("[配置] 生效值: PC通讯=关（PC_ENABLE=0）")

if PEDAL_ENABLE:
    print("[配置] 生效值: 踏板=开 油门=GPIO%s 刹车=GPIO%s 原始值0~65535随帧发PC"
          % (PEDAL_OIL_PIN, PEDAL_BRAKE_PIN))
    print("[配置]   踏板标定在【PC 端 GUI】里做（遥测帧会带上原始值），"
          "本机只负责读 ADC 和接收算好的标定值")
else:
    print("[配置] 生效值: 踏板=关（PEDAL_ENABLE=0），油门/刹车固定发 0")

RAD2DEG = 57.29577951308232


class SpringDamper(object):
    def __init__(self, k_spring, k_damper, k_int=0.0, int_limit=0.0,
                 dead_zone_deg=0.0, max_current=1.0, ema_alpha=1.0,
                 friction_comp=0.0):
        self.k_spring = k_spring
        self.k_damper = k_damper
        self.k_int = k_int
        self.int_limit = int_limit
        self.dead_zone_deg = dead_zone_deg
        self.max_current = max_current
        self.ema_alpha = ema_alpha
        self.friction_comp = friction_comp
        self.integral = 0.0
        self.ema = 0.0

    def reset(self):
        self.integral = 0.0
        self.ema = 0.0

    def update(self, err_deg, speed_dps, dt):
        if abs(err_deg) < self.dead_zone_deg:
            self.integral = 0.0
            spring = 0.0
        else:
            spring = self.k_spring * err_deg
            if self.k_int:
                self.integral += err_deg * dt
                if self.integral > self.int_limit:
                    self.integral = self.int_limit
                elif self.integral < -self.int_limit:
                    self.integral = -self.int_limit
                spring += self.k_int * self.integral
            if abs(err_deg) < self.dead_zone_deg * 1.5:
                spring *= (abs(err_deg) - self.dead_zone_deg) / (self.dead_zone_deg * 0.5)
        torque = spring - self.k_damper * speed_dps
        self.ema += self.ema_alpha * (torque - self.ema)
        out = self.ema
        if self.friction_comp and out != 0.0:
            out += self.friction_comp if out > 0 else -self.friction_comp
        if out > self.max_current:
            return self.max_current
        if out < -self.max_current:
            return -self.max_current
        return out


def clampf(v, lo, hi):
    if v > hi:
        return hi
    if v < lo:
        return lo
    return v


FORCE_CURVE = []       # 力量曲线（角度° → 力 A）：<FCURVE,...> 下发；空 = 用 K_SPRING 线性


def _force_at(ang):
    # 线性插值取 |角度| 对应的力；越界沿用首/末段斜率外推（末段陡 = 限位端止点手感）
    if len(FORCE_CURVE) < 2:
        return None
    xs = [p[0] for p in FORCE_CURVE]
    ys = [p[1] for p in FORCE_CURVE]
    if ang <= xs[0]:
        k = (ys[1] - ys[0]) / (xs[1] - xs[0]) if xs[1] > xs[0] else 0.0
        return max(0.0, ys[0] + k * (ang - xs[0]))
    for i in range(len(xs) - 1):
        if ang <= xs[i + 1]:
            return ys[i] + (ys[i + 1] - ys[i]) * (ang - xs[i]) / (xs[i + 1] - xs[i])
    k = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) if xs[-1] > xs[-2] else 0.0
    return max(0.0, ys[-1] + k * (ang - xs[-1]))


led = None


def led_init():
    global led
    led = status_led.make_led()
    print("[灯] %s" % led.describe())
    return led


def _led(color_name):
    if led is not None:
        led.color(color_name)


def _led_blink(times=1, on_ms=100, off_ms=100):
    if led is not None:
        led.blink(times, on_ms, off_ms)


def fmt(v, spec):
    return "--" if v is None else (spec % v)


def capture_zero(motor, n):
    total = 0.0
    ok = 0
    for _ in range(n):
        p = motor.get_position()
        if p is not None:
            total += p
            ok += 1
        time.sleep_ms(10)
    if ok == 0:
        return None
    return total / ok


def apply_pc_cfg(params, ctrl):
    global TARGET_ANGLE_DEG, MAX_WHEEL_SPEED_DPS, SPEED_DAMP_GAIN, DIR_SIGN
    global VIB_GAIN, VIB_MAX, MAX_CURRENT, VIB_FORCE, VIB_THRESHOLD, VIB_SIGN
    global K_SPRING, K_DAMPER, K_INT, INT_LIMIT, DEAD_ZONE_DEG, EMA_ALPHA, FRICTION_COMP
    applied = []
    for k, v in params.items():
        if k == "K_SPRING":
            ctrl.k_spring = v
            K_SPRING = v
        elif k == "K_DAMPER":
            ctrl.k_damper = v
            K_DAMPER = v
        elif k == "K_INT":
            ctrl.k_int = v
            K_INT = v
        elif k == "INT_LIMIT":
            ctrl.int_limit = v
            INT_LIMIT = v
        elif k == "DEAD_ZONE_DEG":
            ctrl.dead_zone_deg = v
            DEAD_ZONE_DEG = v
        elif k == "MAX_CURRENT":
            ctrl.max_current = v
            MAX_CURRENT = v
        elif k == "EMA_ALPHA":
            ctrl.ema_alpha = clampf(v, 0.05, 1.0)
            EMA_ALPHA = ctrl.ema_alpha
        elif k == "FRICTION_COMP":
            ctrl.friction_comp = v
            FRICTION_COMP = v
        elif k == "TARGET_ANGLE_DEG":
            TARGET_ANGLE_DEG = v
        elif k == "MAX_WHEEL_SPEED_DPS":
            MAX_WHEEL_SPEED_DPS = v
        elif k == "SPEED_DAMP_GAIN":
            SPEED_DAMP_GAIN = v
        elif k == "DIR_SIGN":
            DIR_SIGN = 1 if v >= 0 else -1
        elif k == "VIB_GAIN":
            VIB_GAIN = v
        elif k == "VIB_MAX":
            VIB_MAX = v
        elif k == "VIB_FORCE":
            VIB_FORCE = v
        elif k == "VIB_THRESHOLD":
            VIB_THRESHOLD = clampf(v, 0.0, 0.99)
        elif k == "VIB_SIGN":
            VIB_SIGN = 1 if v >= 0 else -1
        else:
            continue
        applied.append(k)
    if applied and PC_CFG_PERSIST:
        save_persisted(PC_CFG_FILE, PC_CFG_TUNABLE,
                       {k: "%g" % globals()[k] for k in applied})
    return applied


def _clear_motor_error(motor):
    st, er = motor.get_state()
    if not er:
        return
    print("[电机] 报错 0x%08X (%s) —— 发错误复位(0x03)" % (er, error_names(er)))
    motor.error_reset()
    motor.enable()
    motor.set_config(P_CONTROL_MODE, MODE_OPEN_LOOP_CURRENT)
    motor.apply_config()
    st, er = motor.get_state()
    nm = STATE_NAMES[st] if st is not None and 0 <= st < len(STATE_NAMES) else "--"
    print("[电机] 复位%s: 状态=%s 错误=0x%08X"
          % ("成功" if er == 0 else "失败", nm, er if er is not None else -1))
    motor.set_current(0.0)


def _service_motor(motor):
    # PC 发 <SERVICE>（RTUPOUT+LTUPOUT 同按）时执行：不管有没有报错都做一遍
    # 复位 → 使能 → 重设电流直接控制模式 → 应用 → 电流归零
    st, er = motor.get_state()
    print("[电机] 服务: 状态=%s 错误=0x%08X"
          % (st if st is not None else "--", er if er is not None else -1))
    motor.error_reset()
    motor.enable()
    motor.set_config(P_CONTROL_MODE, MODE_OPEN_LOOP_CURRENT)
    motor.apply_config()
    motor.set_current(0.0)
    st, er = motor.get_state()
    nm = STATE_NAMES[st] if st is not None and 0 <= st < len(STATE_NAMES) else "--"
    print("[电机] 服务完成: 状态=%s 错误=0x%08X（%s）"
          % (nm, er if er is not None else -1, error_names(er) if er else "无故障"))


def pc_start():
    try:
        pc = PcLink(uart_id=UART_ID, tx=UART_TX, rx=UART_RX, baud=UART_BAUD)
    except Exception as e:
        print("[PC] UART%d 初始化失败: %s —— 继续，只跑本地力控" % (UART_ID, e))
        print("[PC] 提示: 把 pinconfig.py 的 UART_TX/UART_RX 对调试试"
              "（当前 TX=GPIO%d / RX=GPIO%d；ESP32 UART2 出厂默认是 TX=17/RX=16）"
              % (UART_TX, UART_RX))
        return None

    print("[PC] 接线: ESP32 GPIO%d(TX) -> USB-TTL 的 RX ; "
          "GPIO%d(RX) <- USB-TTL 的 TX ; GND 必须共地" % (UART_TX, UART_RX))
    _sent = []
    for _p in range(16):
        _n = BUTTON_MAP.get(_p, ("--", ""))[0]
        if _n == "--":
            continue
        _n = PC_BUTTON_RENAME.get(_n, _n)
        if _n and _n not in _sent:
            _sent.append(_n)
    print("[PC] 会发给 PC 的按键名(%d个): %s" % (len(_sent), ",".join(_sent)))
    if PC_BUTTON_RENAME:
        print("[PC] 已按 pc_button_rename 改名")
    else:
        print("[PC] PC 端 btn_map.txt 里必须有上面这些名字，否则按键在游戏里无反应")
    if PEDAL_ENABLE and FootPedal is not None:
        print("[PC] 发帧格式: <角度,力矩,实测电流,转速,油门,刹车,油门原始,刹车原始,"
              "K_SPRING,MAX_CURRENT,[按键名...]>")
        print("[PC] 第5/6字段固定 0 —— 踏板归一化已搬到 PC 端；第7/8字段=原始值 0~65535")
    else:
        print("[PC] 发帧格式: <角度,力矩,实测电流,转速,油门,刹车,[按键名...]>  "
              "本车无踏板，油门/刹车固定 0")
    return pc


def main():
    global TARGET_ANGLE_DEG
    global FORCE_CURVE

    if _DOUBLE_RUN:
        print("[启动] 检测到重复运行，本次直接退出（不动 CAN / 不动串口）")
        print("[启动] 请：Ctrl-C 停掉旧的那份 → Ctrl-D 软复位 → 它自己会跑起来")
        return

    print("=" * 64)
    print("小米关节电机 力控方向盘 v0.1  (弹簧 + 阻尼 自动回中)")
    print("=" * 64)

    bus = CAN(CAN_ID, tx=CAN_TX, rx=CAN_RX, baudrate=CAN_BAUD, mode=CAN.NORMAL)
    motor = XiaomiMotor(bus, motor_id=MOTOR_ID, resp_timeout_ms=READ_TIMEOUT_MS)
    print("[CAN] CAN%d 就绪: tx=%d rx=%d %d bps, 电机ID=%d" %
          (CAN_ID, CAN_TX, CAN_RX, CAN_BAUD, MOTOR_ID))

    btns = None
    try:
        btns = WheelButtons(scl_id=I2C_SCL, sda_id=I2C_SDA,
                            address=PCF_ADDR, freq=PCF_FREQ)
        print("[按键] PCF8575 就绪: addr=0x%02X scl=%d sda=%d %dHz" %
              (btns.address, I2C_SCL, I2C_SDA, PCF_FREQ))
        print("[按键] 按键映射来源: %s" % BUTTON_MAP_SOURCE)
        if PCF_ADDR is None:
            print("[按键] 地址是自动扫描得到的。想固定下来就把 pinconfig.py 的 "
                  "PCF_ADDR 改成 0x%02X" % btns.address)
        if btns.pcf.unstable:
            print("[按键] !!! 扫描时地址不稳 —— A0/A1/A2 接触不良/悬空，建议接死")
    except Exception as e:
        print("[按键] PCF8575 初始化失败: %s  —— 继续，只控制电机" % e)
        print("[按键] 想看总线上到底挂了多少器件，在 Thonny 的 REPL 里执行这一行：")
        print("[按键]   import machine; print(machine.I2C(0, scl=machine.Pin(%d), "
              "sda=machine.Pin(%d)).scan())" % (I2C_SCL, I2C_SDA))
        print("[按键]   （正常应该看到 0x20~0x27 里的某一个；空列表 = 一个器件都没应答）")
        if PCF_ADDR is not None:
            print("[按键] PCF_ADDR 现在写死成 0x%02X，改成 None 让它自动扫描试试"
                  % PCF_ADDR)
        else:
            print("[按键] 自动扫描也没找到：查共地 / SCL-SDA 接反 / A0-A2 悬空 / 是否 3V3 供电")

    pc = None
    if not PC_ENABLE:
        print("[PC] PC_ENABLE=0，不启用 PC 通讯")

    pedal = None
    if not PEDAL_ENABLE:
        print("[踏板] PEDAL_ENABLE=0，不读 ADC；发给 PC 的油门/刹车固定 0")
    elif FootPedal is None:
        print("[踏板] foot_pedal.py 没上传或导入失败: %s" % _PEDAL_IMPORT_ERR)
        print("[踏板] 把 foot_pedal.py 也上传到 ESP32 即可；其余功能不受影响")
    else:
        try:
            pedal = FootPedal(**PEDAL_CFG)
            print("[踏板] 接线: 踏板 OUT→GPIO%s(油门)/GPIO%s(刹车)，踏板 VCC→3V3，"
                  "GND 共地" % (PEDAL_OIL_PIN, PEDAL_BRAKE_PIN))
            if not pedal.used():
                print("[踏板] PEDAL_OIL_PIN / PEDAL_BRAKE_PIN 都是 None = 没接踏板，"
                      "原始值固定发 0")
                pedal = None
            else:
                pedal.poll()
                print("[踏板] 就绪: %s（原始值，标定与归一化在 PC 端）" % pedal.detail())
        except Exception as e:
            print("[踏板] 初始化失败: %s: %s —— 继续，原始值发 0"
                  % (type(e).__name__, e))
            pedal = None

    p0 = motor.get_position()
    if p0 is None:
        print("[电机] 第一次读角度失败！排查: 电机上电了吗 / CAN_H-CAN_H CAN_L-CAN_L / "
              "波特率1M / 电机ID=%d / 总线两端120欧终端电阻" % MOTOR_ID)
    else:
        print("[电机] 通联正常，当前角度 %.4f rad" % p0)

    if USE_MODE:
        if motor.enable():
            print("[电机] 使能 OK")
        else:
            print("[电机] 使能命令无响应（也可能已经使能了，继续）")
        time.sleep_ms(200)
        r = motor.set_config(P_CONTROL_MODE, MODE_OPEN_LOOP_CURRENT)
        print("[电机] 切电流直接控制模式: %s" % ("OK" if r else "无响应"))
        time.sleep_ms(100)
        r = motor.apply_config()
        print("[电机] 应用配置: %s" % ("OK" if r == 0 else str(r)))
        time.sleep_ms(300)
        # 限流（参数20 电流限制值）：反打方向盘的能量回馈可能触发过流/母线过压保护，
        # 把电机自己的电流上限也压住，多一层保险（PDF 2.3 节：参数 20，默认 20A）
        r = motor.set_config(P_CURRENT_LIMIT, MOTOR_CURRENT_LIMIT, True)
        print("[电机] 电流限制 %.1fA: %s" % (MOTOR_CURRENT_LIMIT, "OK" if r else "无响应"))
        motor.apply_config()
        motor.set_current(0.0)
        st, er = motor.get_state()
        if st is not None:
            nm = STATE_NAMES[st] if 0 <= st < len(STATE_NAMES) else ("未知(%s)" % st)
            print("[电机] 状态=%s 错误码=0x%08X" % (nm, er))
        if er:
            _clear_motor_error(motor)
    else:
        print("[调试] USE_MODE=0：不使能电机、不输出力矩，只打印角度和按键")

    led_init()

    zero_rad = 0.0
    if ZERO_RAD_MANUAL is not None:
        zero_rad = ZERO_RAD_MANUAL
        print("[零点] 使用手动零点 %.4f rad" % zero_rad)
    else:
        _led("red")
        print("[零点] 正在采零点，请保持方向盘【处于正中且松手】...")
        z = capture_zero(motor, ZERO_SAMPLE_N)
        if z is None:
            print("[零点] 采样失败（读不到角度），本次用 0 rad 当零点")
        else:
            zero_rad = z
            print("[零点] 采样完成 zero=%.4f rad —— 想固定下来就填进 ZERO_RAD_MANUAL" % zero_rad)

    pc = None
    if PC_ENABLE:
        if UL_API_OK:
            pc = pc_start()
        else:
            print("[PC] !!! uart_link.py 是旧版（FRAME_API 太旧），PC 通讯本次停用，本地力控照常")
            print("[PC]     main.py 发帧要传 11 个参数，旧版 build_frame 只收 9 个，一开跑就 TypeError")
            print("[PC]     把最新的 uart_link.py 上传到板子根目录，然后 Ctrl-D 软复位")

    ctrl = SpringDamper(k_spring=K_SPRING, k_damper=K_DAMPER, k_int=K_INT,
                        int_limit=INT_LIMIT, dead_zone_deg=DEAD_ZONE_DEG,
                        max_current=MAX_CURRENT, ema_alpha=EMA_ALPHA,
                        friction_comp=FRICTION_COMP)

    torque = 0.0
    pos_deg = None
    spd_dps = None
    err_deg = None
    last_pos_rad = None
    use_can_speed = True
    spd_fail = 0
    fail = 0
    loops_win = 0
    prev_down = []
    last_t = time.ticks_us()
    t_run = last_t
    t_print = last_t
    t_btn = last_t
    t_pc = last_t
    t_pedal = last_t
    t_er = time.ticks_ms()
    pc_angle = 0.0
    pc_iact = None
    vib_left = 0.0
    vib_right = 0.0
    vib_t = 0
    vib_t0 = 0
    pc_target_t = 0
    down_names = []
    pc_frames = 0

    print("[启动] 进入主循环（Ctrl-C 退出，会自动把力矩归零并失能电机）")
    _led("green")

    try:
        while True:
            loops_win += 1
            now = time.ticks_us()
            now_ms = time.ticks_ms()
            dt = time.ticks_diff(now, last_t) / 1000000.0
            last_t = now
            if dt <= 0.0:
                dt = 0.001

            if pc is not None:
                for cmd in pc.poll():
                    if cmd[0] == "V":
                        vib_left, vib_right = cmd[1], cmd[2]
                        vib_t = now_ms
                    elif cmd[0] == "CFG":
                        if PC_CFG_ACCEPT:
                            got = apply_pc_cfg(cmd[1], ctrl)
                            if got:
                                print("[PC] 在线改参: " +
                                      " ".join("%s=%g" % (k, cmd[1][k]) for k in got))
                                if PC_CFG_PERSIST:
                                    print("[PC] 已固化到 %s（重启自动恢复）；"
                                          "想回到 pinconfig.py 的值就发 <RESET>" % PC_CFG_FILE)
                                else:
                                    print("[PC] PC_CFG_PERSIST=0，只改运行值没写flash；"
                                          "调好记得抄回 pinconfig.py")
                        else:
                            print("[PC] 收到 <CFG> 但 PC_CFG_ACCEPT=0，已忽略")
                    elif cmd[0] == "RESET":
                        clear_persisted(PC_CFG_FILE)
                    elif cmd[0] == "SERVICE":
                        print("[PC] 收到电机服务命令（RTUPOUT+LTUPOUT 同按）")
                        _service_motor(motor)
                        ctrl.reset()
                        torque = 0.0
                    elif cmd[0] == "FCURVE":
                        if len(cmd[1]) >= 2:
                            FORCE_CURVE = [(max(0.0, x), max(0.0, y))
                                           for x, y in sorted(cmd[1])][:12]
                            print("[PC] 力量曲线: %d 个点 %s"
                                  % (len(FORCE_CURVE),
                                     " ".join("%g:%g" % (x, y) for x, y in FORCE_CURVE)))
                            print("[PC]   弹簧项已由曲线接管（K_SPRING 不再参与；"
                                  "阻尼 K_DAMPER 照常）")
                        else:
                            FORCE_CURVE = []
                            print("[PC] 力量曲线已清除，退回 K_SPRING 线性弹簧")
                    elif cmd[0] == "T":
                        TARGET_ANGLE_DEG = cmd[1]
                        pc_target_t = now_ms

                if vib_t and time.ticks_diff(now_ms, vib_t) > VIB_TIMEOUT_MS:
                    vib_left = 0.0
                    vib_right = 0.0
                    vib_t = 0
                    vib_t0 = 0
                if PC_TARGET_TIMEOUT_MS and pc_target_t and \
                        time.ticks_diff(now_ms, pc_target_t) > PC_TARGET_TIMEOUT_MS:
                    TARGET_ANGLE_DEG = 0.0
                    pc_target_t = 0

            if USE_MODE and time.ticks_diff(now_ms, t_er) >= 1000:
                t_er = now_ms
                _st, _er = motor.get_state()
                if _er:
                    _clear_motor_error(motor)
                    ctrl.reset()
                    torque = 0.0

            pos_rad = motor.get_position()

            if pos_rad is None:
                fail += 1
                torque = 0.0
                pos_deg = None
                spd_dps = None
                err_deg = None
                ctrl.reset()
                if USE_MODE:
                    motor.set_current(0.0)
                if fail == 1 or fail % 100 == 0:
                    print("[警告] 读角度失败 %d 次 (%s)" % (fail, motor.last_error))
                time.sleep_ms(2)
            else:
                fail = 0
                spd_rad = None
                if use_can_speed:
                    spd_rad = motor.get_speed()
                    if spd_rad is None:
                        spd_fail += 1
                        if spd_fail >= 10:
                            use_can_speed = False
                            print("[提示] 电机不返回速度(0x0D)，改用位置差分估计速度")
                    else:
                        spd_fail = 0
                if spd_rad is None:
                    spd_rad = 0.0 if last_pos_rad is None else (pos_rad - last_pos_rad) / dt
                last_pos_rad = pos_rad

                pos_deg = (pos_rad - zero_rad) * RAD2DEG * DIR_SIGN
                spd_dps = spd_rad * RAD2DEG * DIR_SIGN
                err_deg = TARGET_ANGLE_DEG - pos_deg

                # 力量曲线【接管弹簧项】：读角度 → 按样本线算力 → 减阻尼 → EMA。
                # PID 的 P（弹簧）在这条路径里完全不参与；阻尼 K_DAMPER 照常。
                if FORCE_CURVE:
                    _f = 0.0
                    if abs(err_deg) >= DEAD_ZONE_DEG:
                        _f = _force_at(abs(err_deg))
                        if err_deg < 0:
                            _f = -_f
                    ctrl.ema += ctrl.ema_alpha * (_f - ctrl.ema)
                    torque = ctrl.ema - K_DAMPER * spd_dps
                else:
                    torque = ctrl.update(err_deg, spd_dps, dt)

                if spd_dps > MAX_WHEEL_SPEED_DPS:
                    torque -= (spd_dps - MAX_WHEEL_SPEED_DPS) * SPEED_DAMP_GAIN
                elif spd_dps < -MAX_WHEEL_SPEED_DPS:
                    torque += (-spd_dps - MAX_WHEEL_SPEED_DPS) * SPEED_DAMP_GAIN

                ramp = time.ticks_diff(now, t_run) / (SOFT_START_MS * 1000.0)
                if ramp < 1.0:
                    torque *= ramp if ramp > 0.0 else 0.0

                if vib_t:
                    if VIB_MODE == "offset":
                        vib = (vib_left - vib_right) * VIB_GAIN
                        torque += clampf(vib, -VIB_MAX, VIB_MAX)
                    else:
                        mag = vib_left if vib_left > vib_right else vib_right
                        if mag > VIB_THRESHOLD:
                            d = vib_left - vib_right
                            if d == 0.0:
                                d = 1.0 if vib_left > 0.0 else -1.0
                            k = (mag - VIB_THRESHOLD) / (1.0 - VIB_THRESHOLD)
                            if k > 1.0:
                                k = 1.0
                            kick = VIB_FORCE * k * (1.0 if d > 0 else -1.0) * VIB_SIGN
                            if VIB_RAMP_MS > 0 and vib_t0 == 0:
                                vib_t0 = now_ms
                            if VIB_RAMP_MS > 0:
                                rr = time.ticks_diff(now_ms, vib_t0) / float(VIB_RAMP_MS)
                                kick *= clampf(rr, 0.0, 1.0)
                            torque += kick
                else:
                    vib_t0 = 0

                torque = clampf(torque, -MAX_CURRENT, MAX_CURRENT)
                pc_angle = pos_deg

                if USE_MODE:
                    motor.set_current(torque)
                    if USE_SYNC:
                        motor.sync()

            if btns is not None and \
                    time.ticks_diff(now, t_btn) >= BUTTON_POLL_MS * 1000:
                t_btn = now
                raw, down = btns.poll()
                if down != prev_down:
                    new_down = [p for p in down if p not in prev_down]
                    new_up = [p for p in prev_down if p not in down]
                    if REPL_PRINT:
                        msg = []
                        if new_down:
                            msg.append("按下 " + ", ".join(WheelButtons.names(new_down)))
                        if new_up:
                            msg.append("松开 " + ", ".join(WheelButtons.names(new_up)))
                        if msg:
                            print("[按键变化] " + "  ".join(msg))
                    prev_down = down
                names = []
                for p in down:
                    n = BUTTON_MAP.get(p, ("--", ""))[0]
                    if n == "--":
                        continue
                    n = PC_BUTTON_RENAME.get(n, n)
                    if n and n not in names:
                        names.append(n)
                down_names = names

            # 踏板 5ms 采一次（不是每圈都采）：给 SAR 采样电容留稳定时间，
            # 每圈都读会导致后读的刹车通道读数顶到 0/65535（回归教训，见维护说明）
            if pedal is not None and time.ticks_diff(now, t_pedal) >= 5000:
                t_pedal = now
                pedal.poll()

            if pc is not None and PC_SEND_INTERVAL_MS and \
                    time.ticks_diff(now, t_pc) >= PC_SEND_INTERVAL_MS * 1000:
                t_pc = now
                if REPL_PRINT and PRINT_CURRENT and USE_MODE:
                    pc_iact = motor.get_current()
                pc_oil = 0.0
                pc_brake = 0.0
                pc_oil_raw = None if pedal is None else pedal.oil.raw
                pc_brake_raw = None if pedal is None else pedal.brake.raw
                pc.send(build_frame(pc_angle, torque, pc_iact,
                                    (0.0 if spd_dps is None else spd_dps),
                                    down_names, pc_oil, pc_brake,
                                    pc_oil_raw, pc_brake_raw,
                                    ctrl.k_spring, ctrl.max_current))

            if REPL_PRINT and time.ticks_diff(now, t_print) >= PRINT_INTERVAL_MS * 1000:
                window = time.ticks_diff(now, t_print) / 1000000.0
                fps = (loops_win / window) if window > 0 else 0.0
                loops_win = 0
                t_print = now

                if btns is not None:
                    detail = btns.detail()
                    if not btns.ok:
                        detail += "  [I2C读失败]"
                else:
                    detail = "PCF8575 未连接"

                pc_txt = ""
                if pc is not None:
                    pc_txt = " PC发帧=%d" % pc.tx_frames
                    if pc.rx_cmds:
                        pc_txt += " PC收令=%d" % pc.rx_cmds
                    if down_names:
                        pc_txt += " 给PC按键=%s" % ",".join(down_names)
                    if vib_t:
                        pc_txt += " 震动=%.2f/%.2f" % (vib_left, vib_right)

                if pedal is not None:
                    pc_txt += " 踏板[%s]" % pedal.detail()

                print("[状态] t=%.1fs 角度=%s度 目标=%+.1f度 误差=%s度 转速=%s度/秒 力矩=%+.3fA%s 环路=%.0fHz%s" % (
                    time.ticks_diff(now, t_run) / 1000000.0,
                    fmt(pos_deg, "%+.1f"), TARGET_ANGLE_DEG, fmt(err_deg, "%+.1f"),
                    fmt(spd_dps, "%+.0f"), torque,
                    ("" if pc_iact is None else " 实测=%+.3fA" % pc_iact), fps, pc_txt))

                if down_names:
                    print("[按键] %s | 按下: %s" % (detail, ", ".join(
                        WheelButtons.names(prev_down))))
                else:
                    print("[按键] %s | 按下: 无" % detail)

    except KeyboardInterrupt:
        print("\n[退出] 收到 Ctrl-C")
    except Exception as e:
        print("\n[异常] %s" % e)
    finally:
        print("[退出] 力矩归零并失能电机...")
        try:
            motor.set_current(0.0)
            time.sleep_ms(50)
            if USE_MODE:
                motor.disable()
        except Exception as e:
            print("[退出] 失能失败: %s" % e)
        _led("black")
        print("[退出] 完成")
        setattr(pinconfig, _RUN_FLAG, False)
        print("[内存] 退出时可用堆: %s" % _kb(_mem_free()))


if __name__ == "__main__":
    main()
