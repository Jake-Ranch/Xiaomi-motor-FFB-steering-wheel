"""
serial_monitor.py — 原始字节监听，专治"为什么收不到消息"
=====================================================================
手柄脚本只会显示"能不能解析成帧"，所以分不清下面三种情况：
   A) 一个字节都没收到        → 物理链路不通（线/共地/TX-RX/端口）
   B) 收到字节了，但不是 <...> → 连错口了（多半是 ESP32 板载 REPL 口）
   C) 收到 <...> 帧了          → 链路是通的，问题在手柄脚本那侧

用法：
    python serial_monitor.py                  # 监听 btn_map.txt 里配的口
    python serial_monitor.py --port COM8      # 指定口
    python serial_monitor.py --scan           # 【推荐】逐个口试，看哪个口真的有数据
    python serial_monitor.py --seconds 5      # 只监听 5 秒
"""

import argparse
import ast
import os
import sys
import time

try:
    import serial
    import serial.tools.list_ports as lp
except ImportError:
    print("缺少 pyserial：python -m pip install pyserial")
    raise SystemExit(1)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def read_configured_port():
    """从同目录 btn_map.txt 读 port / baudrate"""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "btn_map.txt")
    port, baud = "COM5", 115200
    if os.path.exists(path):
        # utf-8-sig：吃掉可能存在的 BOM，否则第一行会解析出 '\ufeff#' 这种怪键
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                k, v = k.strip(), v.strip()
                if k == "port":
                    port = v
                elif k == "baudrate":
                    baud = int(v)
    return port, baud


def list_ports():
    ports = [p for p in lp.comports()]
    print("系统里的串口:")
    if not ports:
        print("   （一个都没有 —— 设备没插好或驱动没装）")
    for p in ports:
        print("   %-8s %s" % (p.device, p.description))
    return [p.device for p in ports]


def listen(port, baud, seconds, verbose=True):
    """
    监听一个口，返回统计字典。--scan / --baud-scan 都复用它。

    除了行数/帧数，还会统计【可打印字符比例】:
      正常 ASCII 帧数据 -> 可打印比例 > 90%
      波特率不对/信号坏  -> 可打印比例 ~50%（一堆乱码）
    这是判断"波特率错了 vs 真收到帧"的关键指标。
    """
    st = {"port": port, "bytes": 0, "lines": 0, "frame_lines": 0,
          "open_error": None, "samples": [], "nonframe_samples": [],
          "printable": 0, "raw_head": b""}
    try:
        ser = serial.Serial(port, baud, timeout=0.2)
    except Exception as e:
        st["open_error"] = "%s: %s" % (type(e).__name__, e)
        return st

    buf = b""
    t0 = time.time()
    try:
        while time.time() - t0 < seconds:
            n = ser.in_waiting
            data = ser.read(n if n else 1)
            if not data:
                continue
            st["bytes"] += len(data)
            if len(st["raw_head"]) < 160:
                st["raw_head"] += data[:160 - len(st["raw_head"])]
            # 可打印 ASCII（含 \r\n\t）占比
            for b in data:
                if 32 <= b < 127 or b in (9, 10, 13):
                    st["printable"] += 1
            buf += data
            while b"\n" in buf:
                raw, _, buf = buf.partition(b"\n")
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                st["lines"] += 1
                is_frame = line.startswith("<") and line.endswith(">")
                if is_frame:
                    st["frame_lines"] += 1
                if len(st["samples"]) < 8:
                    st["samples"].append(line[:110])
                if not is_frame and len(st["nonframe_samples"]) < 5:
                    st["nonframe_samples"].append(line[:110])
            # 没有换行的连续数据也要展示
            if len(buf) > 200:
                if len(st["samples"]) < 8:
                    st["samples"].append("[无换行]" + buf[:80].decode("utf-8", "replace"))
                buf = b""
    except Exception as e:
        st["open_error"] = "读取中出错: %s" % e
    finally:
        try:
            ser.close()
        except Exception:
            pass
    return st


def report(port, st, baud):
    print("\n" + "=" * 62)
    print("端口 %s @ %d   监听结果" % (port, baud))
    print("=" * 62)
    if st["open_error"]:
        print("  ❌ 打不开: %s" % st["open_error"])
        low = st["open_error"].lower()
        if "拒绝访问" in st["open_error"] or "permission" in low:
            print("     → 被别的程序占用了。关掉 Thonny / 串口助手 / 其它监听脚本")
        elif "找不到" in st["open_error"] or "could not open" in low:
            print("     → 这个口现在不存在")
        return
    pr = (st["printable"] * 100.0 / st["bytes"]) if st["bytes"] else 0.0
    print("  收到字节数 : %d" % st["bytes"])
    print("  收到行数   : %d" % st["lines"])
    print("  其中 <...> 帧: %d" % st["frame_lines"])
    print("  可打印字符 : %.1f%%   （正常 ASCII 帧 >90%%，乱码约 50%%）" % pr)

    if st["bytes"] == 0:
        print("\n  ❌ 一个字节都没收到 —— 这是【物理链路】问题，不是软件问题。按顺序查：")
        print("     1) 共地了吗？转换器 GND 必须接 ESP32 GND")
        print("     2) 接线方向：ESP32 GPIO17(TX) → 转换器 RX ；ESP32 GPIO16(RX) ← 转换器 TX")
        print("     3) 这个口是接 GPIO17/16 的那个转换器吗？（板载 USB 口是 REPL，不是数据口）")
        print("     4) ESP32 到底在不在跑 main.py？去看它的 REPL（USB 口）有没有报错")
        print("     5) pinconfig.py 里 PC_ENABLE 是不是 1")
    elif st["frame_lines"] > 0:
        print("\n  ✅ 收到正常帧了！链路是通的。")
        print("     如果手柄脚本还收不到，那是脚本侧的问题（端口号/波特率/占用）")
        print("\n  收到的帧样本:")
        for s in st["samples"]:
            print("     | %s" % s)
    elif pr < 75:
        # 有数据但一堆乱码 —— 信号/波特率问题，不是"连错口"
        print("\n  ❌ 全是乱码（可打印率只有 %.0f%%）—— 收到的是【损坏的数据】，" % pr)
        print("     既不是人话日志、也不是合法帧。按可能性排序：")
        print("     1) 【波特率不对】—— 跑:  python serial_monitor.py --port %s --baud-scan" % port)
        print("     2) 【没共地】转换器 GND 必须和 ESP32 GND 连在一起")
        print("     3) 电平不匹配（确认转换器是 3.3V 电平）")
        print("     4) 杜邦线太长/接触不良")
        print("     5) 转换器 RX 接到了 ESP32 的 RX 脚（应该接 TX 脚 GPIO17）")
        print("\n     原始字节（前 80 个）:")
        _hexdump(st["raw_head"][:80])
    else:
        print("\n  ⚠️ 有可读数据、但没有 <...> 帧。内容样本:")
        for s in (st["nonframe_samples"] or st["samples"]):
            print("        | %s" % s)
        print("     → 如果这是 [状态]/[按键] 那种人话日志 = 连错口了（那是 REPL 口）")
        print("     → 如果内容奇怪 = 跑 --baud-scan 查波特率")


def _hexdump(data):
    """打十六进制 + ASCII，方便看字节规律（判断波特率/位错误）"""
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        hx = " ".join("%02X" % b for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print("       %04X  %-47s  %s" % (i, hx, asc))


# 常见波特率（ESP32 和 PC 都支持的）
COMMON_BAUDS = (9600, 19200, 38400, 57600, 74880, 115200, 230400, 460800, 921600)


def baud_scan(port, seconds=2.0):
    """
    逐个波特率试一遍，看哪个能解出合法帧。
    波特率不对时收到的就是乱码 —— 这个扫描能直接找出真实的波特率。
    """
    print("\n" + "=" * 62)
    print("  波特率扫描：每个波特率听 %.1f 秒" % seconds)
    print("=" * 62)
    results = []
    for baud in COMMON_BAUDS:
        st = listen(port, baud, seconds)
        if st["open_error"]:
            print("  %-7d  打不开: %s" % (baud, st["open_error"]))
            break
        pr = (st["printable"] * 100.0 / st["bytes"]) if st["bytes"] else 0.0
        tag = ""
        if st["frame_lines"] > 0:
            tag = "  ← ★★★ 就是它！解出 %d 帧" % st["frame_lines"]
        elif pr > 90 and st["bytes"] > 0:
            tag = "  ← 可读文本（但不是帧，可能是 REPL 日志）"
        results.append((baud, st["bytes"], pr, st["frame_lines"]))
        print("  %-7d  字节%-7d 可打印%5.1f%%  帧%-4d%s"
              % (baud, st["bytes"], pr, st["frame_lines"], tag))

    print("\n" + "-" * 62)
    best = [r for r in results if r[3] > 0]
    if best:
        print("  ✅ 结论：真实波特率应该是 %d" % best[0][0])
        print("     → 把 pinconfig.py 的 UART_BAUD 和 btn_map.txt 的 baudrate 都改成 %d"
              % best[0][0])
    elif any(r[2] > 90 and r[1] > 0 for r in results):
        print("  ⚠️ 有可读文本但不是帧 —— 多半是连错口（REPL 日志），不是波特率问题")
    elif any(r[1] > 0 for r in results):
        print("  ❌ 所有波特率下都是乱码 —— 不是波特率问题，是【信号质量】：")
        print("     1) 共地（最常见）")
        print("     2) 转换器 RX 接错脚 / 线材太长")
        print("     3) 电平不匹配")
        print("     验证转换器本身：用杜邦线把转换器自己的 TX 和 RX 短接，")
        print("     然后在串口助手打字 —— 能回显就说明转换器是好的")
    else:
        print("  ❌ 所有波特率都没收到字节 —— 链路根本没通")


def main():
    default_port, default_baud = read_configured_port()
    ap = argparse.ArgumentParser(description="原始串口监听（排查收不到消息）")
    ap.add_argument("--port", default=default_port,
                    help="要监听的口 (默认: btn_map.txt 里的 %s)" % default_port)
    ap.add_argument("--baudrate", type=int, default=default_baud)
    ap.add_argument("--seconds", type=float, default=5.0, help="监听多少秒 (默认 5)")
    ap.add_argument("--scan", action="store_true",
                    help="逐个口试一遍，看哪个口真的有数据（强烈推荐）")
    ap.add_argument("--baud-scan", action="store_true",
                    help="【乱码时用这个】逐个波特率试，找出真实波特率")
    ap.add_argument("--hex", action="store_true",
                    help="只做原始十六进制转储（看字节规律）")
    args = ap.parse_args()

    print("=" * 62)
    print("  串口原始监听 —— 用来回答「为什么收不到消息」")
    print("=" * 62)
    ports = list_ports()
    print("\nbtn_map.txt 里配置的是: %s @ %d" % (default_port, default_baud))

    if args.baud_scan:
        baud_scan(args.port, args.seconds)
        return

    if args.hex:
        st = listen(args.port, args.baudrate, args.seconds)
        if st["open_error"]:
            print("  ❌ 打不开: %s" % st["open_error"])
            return
        print("\n  收到 %d 字节，原始十六进制（前 160 字节）:" % st["bytes"])
        _hexdump(st["raw_head"])
        return

    if args.scan:
        # 只跳过蓝牙串口（描述里带"蓝牙"/Bluetooth）。
        # 别按 COM 号硬编码跳过 —— 之前我硬写了跳过 COM9，恰好把该试的口跳过了。
        # 名字里含 CH340 的排在最前面（那才是我们的数据口）。
        real, pref = [], []
        for p in lp.comports():
            desc = (p.description or "") + (p.manufacturer or "")
            if "蓝牙" in desc or "Bluetooth" in desc or "BTHENUM" in (p.hwid or ""):
                continue
            text = " ".join(str(x) for x in (p.device, p.description, p.manufacturer,
                                             p.product, p.hwid) if x).lower()
            if "ch340" in text:
                pref.append(p.device)
            else:
                real.append(p.device)
        real = pref + real
        if not real:
            print("\n没有可试的串口。先把 USB-TTL 插上。")
            return
        print("\n逐个监听每个口 %.0f 秒（跳过蓝牙；含 CH340 的优先）..." % args.seconds)
        print("要试的口: %s%s" % (", ".join(real),
                              "   （前 %d 个名字含 CH340）" % len(pref) if pref else ""))
        best = []
        for p in real:
            print("\n--- 试 %s ---" % p)
            st = listen(p, args.baudrate, args.seconds)
            report(p, st, args.baudrate)
            if st["frame_lines"] > 0:
                best.append((p, "有 <...> 帧 ✅"))
            elif st["bytes"] > 0:
                best.append((p, "有数据但不是帧 ⚠️"))
        print("\n" + "=" * 62)
        print("  汇总")
        print("=" * 62)
        if not best:
            print("  ❌ 所有口都没收到任何数据。")
            print("     → 问题在物理链路或 ESP32 没在跑 main.py，不在 PC 端端口选择")
        else:
            for p, tag in best:
                print("  %-8s %s" % (p, tag))
            good = [p for p, t in best if "✅" in t]
            if good:
                print("\n  → 把 btn_map.txt 的 port 改成 %s" % good[0])
        return

    st = listen(args.port, args.baudrate, args.seconds)
    report(args.port, st, args.baudrate)


if __name__ == "__main__":
    main()
