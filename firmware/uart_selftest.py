"""
uart_selftest.py — UART2 自检（回答"ESP32 到底有没有往 UART2 发数据"）
=====================================================================
当前配置：UART2  TX=GPIO17  RX=GPIO16   （ESP32 出厂默认引脚）

两个测试，建议按顺序做：

【测试A：回环】—— 最决定性，只要一根杜邦线，不需要 USB-TTL/电脑
    1. 用一根杜邦线把 ESP32 的 GPIO17(TX) 和 GPIO16(RX) 直接短接
    2. REPL 里运行：  import uart_selftest; uart_selftest.loopback()
    3. 结果：
       读回来了  -> UART2 和这两个脚完全正常，问题在外部接线/转换器
       没读回来  -> UART2 在这块板子/这个固件上用不了（引脚被占 或 固件问题）

【测试B：外发】—— 用来看是哪一组引脚/串口能出去
    1. 拆掉短接线，把 USB-TTL 接到 ESP32 的 GPIO17(TX) / GPIO16(RX) / GND
    2. REPL 里运行：  import uart_selftest
    3. 看串口助手收到哪一组横幅（group=1..4）

注：脚本会先尝试从 pinconfig.py 读 UART_TX/UART_RX 作为"组1"，
    读不到就用出厂默认 17/16。
"""

import sys
import time
from machine import UART, Pin

# 组1 用配置里的值（和 pinconfig.py 保持一致）；读不到就退回出厂默认
try:
    from pinconfig import UART_TX as CFG_TX, UART_RX as CFG_RX
except Exception:
    CFG_TX, CFG_RX = 17, 16

BANNER = b"<SELFTEST,group=%d,tx=%d,rx=%d,n=%d>\n"


def _mk(uart_id, tx, rx):
    """
    建 UART。

    ⚠️ 关键坑：有些自己编译的固件（v1.19.1-529-gdaf16826e-dirty）里
       UART() 的 tx/rx **只接受整数 GPIO 号**，传 Pin 对象会抛
       `TypeError: can't convert Pin to int`。
       所以先试整数，再试 Pin，最后退回不带 timeout 的老签名。
    """
    if tx is None:
        return UART(uart_id, baudrate=115200)
    fns = (
        lambda: UART(uart_id, baudrate=115200, tx=tx, rx=rx, timeout=0),
        lambda: UART(uart_id, baudrate=115200, tx=tx, rx=rx),
        lambda: UART(uart_id, baudrate=115200, tx=Pin(tx), rx=Pin(rx), timeout=0),
        lambda: UART(uart_id, baudrate=115200, tx=Pin(tx), rx=Pin(rx)),
    )
    last = None
    for fn in fns:
        try:
            return fn()
        except Exception as e:
            last = e
    raise last


def _drain(u):
    """把接收缓冲清空"""
    n = 0
    while u.any():
        d = u.read(u.any())
        if not d:
            break
        n += len(d)
    return n


# ============================================================
# 测试A：回环（GPIO16 和 GPIO17 短接）
# ============================================================
def loopback(uart_id=2, tx=None, rx=None, rounds=5):
    if tx is None:
        tx, rx = CFG_TX, CFG_RX
    print("=" * 58)
    print("测试A：UART 回环自检  (UART%d, tx=GPIO%s, rx=GPIO%s)" % (uart_id, tx, rx))
    print("=" * 58)
    print("前提：GPIO%d 和 GPIO%d 必须用一根杜邦线直接短接！" % (tx, rx))
    print("      （这一步不需要 USB-TTL，也不需要电脑）")

    try:
        u = _mk(uart_id, tx, rx)
    except Exception as e:
        print("❌ 建 UART 失败: %s: %s" % (type(e).__name__, e))
        print("   → 这个 UART/引脚组合在你固件上不可用，试 uart_id=1 或换引脚")
        return False

    print("UART 对象: %r" % (u,))
    _drain(u)
    ok = 0
    for i in range(rounds):
        payload = b"LOOPBACK-U%d-%d-%d\n" % (uart_id, tx, i)
        u.write(payload)
        time.sleep_ms(120)          # 等数据从 TX 绕回 RX
        got = u.read(u.any()) if u.any() else None
        if got and payload.strip() in got:
            ok += 1
            print("  第%d次: ✅ 读回 %r" % (i + 1, got))
        else:
            print("  第%d次: ❌ 没读回（收到 %r）" % (i + 1, got))
    try:
        u.deinit()
    except Exception:
        pass

    print("-" * 58)
    if ok == rounds:
        print("✅ 回环全部成功 —— UART%d 在 GPIO%s/GPIO%s 上完全正常！" % (uart_id, tx, rx))
        print("   → ESP32 侧没问题。收不到数据就是【外部接线】的事：")
        print("     1) 转换器的 RX 要接 ESP32 的 GPIO%d(TX)" % tx)
        print("     2) 转换器的 TX 要接 ESP32 的 GPIO%d(RX)" % rx)
        print("     3) 转换器的 GND 必须接 ESP32 的 GND（共地！）")
        print("     4) 串口助手选的端口/波特率对不对（115200）")
        print("     5) 别忘了把 GPIO%d-GPIO%d 的短接线拆掉再测外发" % (tx, rx))
        return True
    if ok > 0:
        print("⚠️ 部分成功 —— 接触不良或线太长，检查短接线")
        return False
    print("❌ 一次都没读回。可能原因：")
    print("   1) 短接线没接好 / 接错脚了")
    print("   2) UART%d 的这两个脚被别的东西占了（CAN？PSRAM？）" % uart_id)
    print("   3) 这个固件不支持 UART%d 在这两个脚上" % uart_id)
    print("   → 试：uart_selftest.loopback(uart_id=2, tx=%d, rx=%d)" % (rx, tx))
    print("     或：uart_selftest.loopback(uart_id=1, tx=%d, rx=%d)" % (tx, rx))
    return False


# ============================================================
# 测试B：外发（接 USB-TTL，看串口助手收到哪一组）
# ============================================================
def _send(u, group, tx, rx, count=30, gap_ms=40):
    ok = 0
    for i in range(count):
        try:
            u.write(BANNER % (group, tx, rx, i))
            ok += 1
        except Exception as e:
            print("   写失败:", e)
            break
        time.sleep_ms(gap_ms)
    return ok


def _try_one(group, uart_id, tx, rx):
    print("\n--- 组%d: UART%d tx=%s rx=%s ---" % (group, uart_id, tx, rx))
    try:
        u = _mk(uart_id, tx, rx)
    except Exception as e:
        print("   建 UART 失败: %s: %s" % (type(e).__name__, e))
        return False
    print("   UART 建好了: %r" % (u,))
    n = _send(u, group, tx if tx is not None else -1, rx if rx is not None else -1)
    print("   已写 %d 帧" % n)
    # 排空：UART 有 256 字节发送缓冲，deinit() 可能把还没发出去的数据丢掉。
    # 30 帧 ×约40字节 ≈ 1200 字节 @115200 ≈ 105ms，等 300ms 足够发完。
    time.sleep_ms(300)
    try:
        u.deinit()
    except Exception:
        pass
    time.sleep_ms(300)
    return True


def main():
    print("=" * 58)
    print("UART 自检")
    print("=" * 58)
    print("固件 : %s" % sys.version)
    print("平台 : %s" % sys.platform)
    print("组1 用配置值: TX=GPIO%d  RX=GPIO%d" % (CFG_TX, CFG_RX))
    print()
    print("【测试B：外发】4 组各发 30 帧，看串口助手收到哪一组")
    print()
    # 组1 = pinconfig.py 里配的（当前 = 出厂默认 17/16）
    _try_one(1, 2, CFG_TX, CFG_RX)
    # 组2 = 对调
    _try_one(2, 2, CFG_RX, CFG_TX)
    # 组3 = 换 UART1，同样的脚
    _try_one(3, 1, CFG_TX, CFG_RX)
    # 组4 = 完全不指定引脚，用固件默认
    _try_one(4, 2, None, None)
    print("\n" + "=" * 58)
    print("自检结束。看串口助手收到哪一组（横幅里有 group=N）：")
    print("  组1: UART2 tx=GPIO%d rx=GPIO%d  ← 和 pinconfig.py 一致" % (CFG_TX, CFG_RX))
    print("  组2: UART2 tx=GPIO%d rx=GPIO%d  ← 对调" % (CFG_RX, CFG_TX))
    print("  组3: UART1 tx=GPIO%d rx=GPIO%d" % (CFG_TX, CFG_RX))
    print("  组4: UART2 用固件默认引脚")
    print()
    print("  * 收到组1 → 配置就是对的，问题在 main.py 侧（上传全了吗？）")
    print("  * 只收到组2 → 接线是反的：要么把转换器 RX 挪到 GPIO%d，" % CFG_TX)
    print("                要么把 pinconfig.py 的 UART_TX/UART_RX 对调")
    print("  * 只收到组4 → 用固件默认引脚(17/16)即可，正好和现在配置一致")
    print("  * 全都没收到 → 硬件/接线问题，请做【测试A：回环】")
    print()
    print("回环测试（最决定性，只要一根线）：")
    print("  1. 用杜邦线短接 GPIO%d(TX) 和 GPIO%d(RX)" % (CFG_TX, CFG_RX))
    print("  2. 运行 uart_selftest.loopback()")
    print("=" * 58)


if __name__ == "__main__":
    main()
