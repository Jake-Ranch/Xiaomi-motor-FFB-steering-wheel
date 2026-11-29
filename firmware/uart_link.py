# uart_link.py — 和电脑的串口通讯（UART2，协议对齐 CNC 步进力控方向盘）

from machine import UART, Pin
import time

# 单条命令行最大长度，超过就丢掉（防止 PC 发垃圾把内存吃光）
MAX_LINE = 256

# FRAME_API 版本号：main.py 启动时会核对，对不上就报 "uart_link.py 太旧"
FRAME_API = 3


def build_frame(angle, torque, iact, speed, buttons, oil=0.0, brake=0.0,
                oil_raw=None, brake_raw=None, k_spring=None, max_current=None):
    # 拼一帧发给 PC：前 6 个字段同 CNC 项目，后面是踏板原始值 + K_SPRING/MAX_CURRENT 回读
    if buttons:
        btn = "['" + "','".join(buttons) + "']"
    else:
        btn = "[]"
    return "<%.1f,%.2f,%.2f,%.0f,%.3f,%.3f,%d,%d,%.4f,%.2f,%s>\n" % (
        angle, torque, (0.0 if iact is None else iact), speed, oil, brake,
        0 if oil_raw is None else int(oil_raw),
        0 if brake_raw is None else int(brake_raw),
        0.0 if k_spring is None else k_spring,
        0.0 if max_current is None else max_current, btn)


def make_uart(uart_id, tx, rx, baud):
    # 老固件的 UART() 只吃整数 GPIO 号，所以先试整数、再试 Pin 对象、最后退回老签名
    fns = (
        lambda: UART(uart_id, baudrate=baud, tx=tx, rx=rx, timeout=0),
        lambda: UART(uart_id, baudrate=baud, tx=tx, rx=rx),
        lambda: UART(uart_id, baudrate=baud, tx=Pin(tx), rx=Pin(rx), timeout=0),
        lambda: UART(uart_id, baudrate=baud, tx=Pin(tx), rx=Pin(rx)),
    )
    last_err = None
    for fn in fns:
        try:
            return fn()
        except Exception as e:
            last_err = e
    raise last_err


class PcLink(object):
    # PC 串口链路：发遥测帧 + 非阻塞收命令
    def __init__(self, uart_id=2, tx=17, rx=16, baud=115200, verbose=True):
        self.uart = make_uart(uart_id, tx, rx, baud)
        self.uart_id = uart_id
        self.tx = tx
        self.rx = rx
        self.baud = baud
        self.buf = b""          # 半截行的缓冲（串口一次不一定收完整行）
        self.tx_frames = 0      # 发出多少帧
        self.rx_cmds = 0        # 收到多少条命令
        self.rx_bad = 0         # 收到多少行看不懂的
        self.last_rx_ms = 0     # 最近一次收到命令的时间（判断 PC 在不在线）
        if verbose:
            print("[PC] UART%d 就绪: TX=GPIO%d RX=GPIO%d %d bps" %
                  (uart_id, tx, rx, baud))

    # ---------------- 发送 ----------------
    def send(self, text):
        # 发一行（自己带 \n）。失败返回 False，不抛异常
        try:
            self.uart.write(text.encode() if isinstance(text, str) else text)
            self.tx_frames += 1
            return True
        except Exception:
            return False

    # ---------------- 接收 ----------------
    def poll(self):
        # 非阻塞读，返回命令列表：('V',左,右) / ('CFG',{...}) / ('RESET',) / ('T',角度)
        out = []
        try:
            # 用 any() + read(n) 而不是 read()：不依赖 timeout=0 的语义
            n = self.uart.any()
            if not n:
                return out
            data = self.uart.read(n)
        except Exception:
            return out
        if not data:
            return out

        self.buf += data

        # 丢掉第一个 '<' 之前的所有垃圾（串口上电/PC 重启时的乱码会毒死下一帧）
        j = self.buf.find(b"<")
        if j < 0:
            self.rx_bad += 1
            self.buf = b""
            return out
        if j > 0:
            self.rx_bad += 1
            self.buf = self.buf[j:]

        # ---- 按 \n 切行 ----
        while True:
            i = self.buf.find(b"\n")
            if i < 0:
                break
            line = self.buf[:i]
            self.buf = self.buf[i + 1:]
            cmd = parse_line(line)
            if cmd is None:
                self.rx_bad += 1
            else:
                self.rx_cmds += 1
                self.last_rx_ms = time.ticks_ms()   # 用来判断 PC 在不在线
                out.append(cmd)

        # 有帧头但迟迟没有 \n 且已超长：坏帧，丢掉（防止缓冲无限涨）
        if len(self.buf) > MAX_LINE:
            self.buf = b""
            self.rx_bad += 1
        return out


def parse_line(line):
    # 解析一行 PC 命令，认不出来返回 None
    if isinstance(line, (bytes, bytearray)):
        try:
            s = line.decode()
        except Exception:
            return None
    else:
        s = line
    s = s.strip()
    if len(s) < 3 or not s.startswith("<") or not s.endswith(">"):
        return None
    body = s[1:-1]

    if body == "SERVICE" or body.startswith("SERVICE,"):
        # PC 让本机做一次电机服务：错误复位 → 使能 → 重设控制模式 → 应用 → 电流归零
        return ("SERVICE",)

    if body == "RESET" or body.startswith("RESET,"):
        # PC 让本机删掉固化参数文件（wheel_cfg.txt）
        return ("RESET",)

    if body.startswith("V,"):
        p = body.split(",")
        if len(p) < 3:
            return None
        try:
            return ("V", float(p[1]), float(p[2]))
        except ValueError:
            return None

    if body.startswith("CFG,"):
        d = {}
        for item in body[4:].split(","):
            if "=" not in item:
                continue
            k, v = item.split("=", 1)
            k = k.strip()
            try:
                d[k] = float(v.strip())
            except ValueError:
                pass          # 认不出的值直接跳过，不影响其它参数
        return ("CFG", d) if d else None

    if body.startswith("FCURVE,"):
        # 力量曲线：<FCURVE,角度1:力1,角度2:力2,...>（角度升序、≥0，力≥0）
        # 空串 <FCURVE,> = 清掉曲线，退回 K_SPRING 线性弹簧
        pts = []
        for item in body[7:].split(","):
            if ":" not in item:
                continue
            x, y = item.split(":", 1)
            try:
                pts.append((float(x.strip()), float(y.strip())))
            except ValueError:
                continue
        if len(pts) >= 2 or body.endswith(","):
            return ("FCURVE", pts)
        return None

    if body.startswith("T,"):
        p = body.split(",")
        if len(p) < 2:
            return None
        try:
            return ("T", float(p[1]))
        except ValueError:
            return None

    return None
