"""
memcheck.py — 内存体检（ESP32-WROOM / MicroPython）
=====================================================

什么时候用它
------------
一旦看到 `MemoryError: memory allocation failed` 或者程序行为古怪（按键扫不到、
电机读超时、串口没数据），先跑这个，**一次就能看出到底是谁把内存吃光了**。

怎么用
------
1. Thonny 里先按 **Ctrl-D 软复位**（这一步不能省！Ctrl-C 只是停程序，
   上一份占的内存和模块不会释放，测出来的数会全是错的）
2. 打开本文件 -> **Run current script**
3. 把打印出来的整段内容发我

[!] 注意：板子上电会**自动运行 main.py**，它会把一堆模块 import 进来并占住内存，
    所以上面第 2 步测到的"开机可用堆"其实已经是被 main.py 占过之后的数。
    想量到**真正的干净基线**（也就是"这块板子到底有多少内存可用"），按这个来：

      a. 在 Thonny 的文件面板里把 `main.py` 改名成 `main_off.py`
         （右键 -> Rename；这样开机就没有 main.py 可跑了）
      b. 按 **Ctrl-D** -> 板子会停在干净的 REPL 上
      c. 跑本文件（Run current script）
      d. 测完把名字改回 `main.py`，再 Ctrl-D 恢复

    两种数都很有用：干净基线回答"板子有多少内存"，
    被 main.py 占过之后的数回答"跑完主程序还剩多少"。

它会告诉你四件事
----------------
* 刚开机到底有多少可用堆（正常 WROOM 应该有 ~90KB 以上）
* 每个模块 import 一次要吃掉多少内存、还剩多少
* 哪个文件在设备上没传全（大小对不上就是上传断了）
* 哪个模块 import 失败（比如 MemoryError 会当场告诉你是哪一个）

[!] 跑完记得再按一次 Ctrl-D，把这次 import 的模块清掉，再跑 main.py。
"""

import gc
import sys


def kb(n):
    if n is None:
        return "未知"
    return "%.1fKB" % (n / 1024.0)


def free():
    """回收一次垃圾再问可用堆 —— 不 collect 的话数字会偏小、看着吓人"""
    try:
        gc.collect()
        return gc.mem_free()
    except Exception:
        return None


# 项目里的模块（顺序 = main.py 的导入顺序）
MODULES = [
    "pinconfig",       # 唯一配置文件
    "xiaomi_motor",    # CAN 驱动
    "wheel_buttons",   # 按键
    "pcf8575",         # 按键芯片
    "uart_link",       # 串口协议
    "foot_pedal",      # 踏板 ADC
    "pedal_cal",       # 踏板标定的纯逻辑（统计 / 标定文件 / 两段采样）
    "pedal_init",      # 踏板初始化流程（依赖 pedal_cal）
    "status_led",      # 状态灯
]

# 这几个文件应该在设备上（大小仅供参考，能对上一个数量级就行）
FILES = ["main.py", "pinconfig.py", "xiaomi_motor.py", "wheel_buttons.py",
         "pcf8575.py", "uart_link.py", "foot_pedal.py", "pedal_cal.py",
         "pedal_init.py", "status_led.py"]

print("=" * 62)
print("ESP32 内存体检")
print("=" * 62)
print("固件: %s" % sys.version)
print("平台: %s" % sys.platform)
try:
    import micropython
    print("micropython 模块: 有")
except Exception:
    print("micropython 模块: 没有")

base = free()
print("-" * 62)
print("刚开机（只 import 了 gc/sys）可用堆: %s" % kb(base))
if base is None:
    print("  [!] 这个固件没有 gc.mem_free()，下面的数字都会是未知")
elif base < 30000:
    print("  [!] 偏少！正常 WROOM 开机应该有 90KB 以上。")
    print("     你刚才按 Ctrl-D 了吗？没按的话先按了再来一次。")
else:
    print("  OK 正常范围")

# ---------------- 逐个 import，看谁最费内存 ----------------
print("-" * 62)
print("逐个 import（每一项都是【这一次 import 用掉多少】）:")
total_used = 0
worst = None
for name in MODULES:
    before = free()
    try:
        __import__(name)
    except MemoryError:
        print("  %-15s XX MemoryError！此时只剩 %s —— 就是它把堆吃爆的"
              % (name, kb(free())))
        break
    except Exception as e:
        print("  %-15s X 导入失败 %s: %s" % (name, type(e).__name__, e))
        continue
    after = free()
    used = (before - after) if (before is not None and after is not None) else None
    if used is not None:
        total_used += used
        if worst is None or used > worst[1]:
            worst = (name, used)
    print("  %-15s 用掉 %-9s 剩 %s" % (name, kb(used), kb(after)))

print("-" * 62)
print("全部 import 完，累计用掉约 %s" % kb(total_used))
if worst:
    print("最费内存的是: %s（%s）" % (worst[0], kb(worst[1])))
print("现在可用堆: %s" % kb(free()))
print("（main.py 自己编译还要占一块，所以跑真正的程序时留 30KB 以上比较安全）")

# ---------------- 文件在设备上全不全 ----------------
print("-" * 62)
print("设备上的文件大小（对不上就是上传断了/没传全）:")
try:
    listing = {}
    for n in __import__("os").listdir("/"):
        if n.endswith(".py"):
            try:
                listing[n] = __import__("os").stat(n)[6]
            except Exception:
                listing[n] = -1
    for f in FILES:
        size = listing.pop(f, None)
        if size is None:
            print("  %-16s X 设备上没有这个文件" % f)
        elif size <= 0:
            print("  %-16s X 大小读不出来（文件坏了？）" % f)
        else:
            print("  %-16s %6d 字节" % (f, size))
    for f in sorted(listing):
        print("  %-16s %6d 字节（多余的）" % (f, listing[f]))
except Exception as e:
    print("  列目录失败: %s: %s" % (type(e).__name__, e))

# ---------------- 结论 ----------------
print("=" * 62)
print("怎么读这份报告：")
print("  · 开机可用堆 < 30KB  -> 先确认你按了 Ctrl-D；还是这么少就是固件的堆太小")
print("  · 某个模块 import 直接 MemoryError -> 它前面那个模块太大，把代码拆小一点")
print("  · 文件大小明显偏小 -> 那个文件上传断了，重新上传")
print("  · 全部正常但还是崩 -> 把这份报告发我，按【谁最费内存】来精简代码")
print("=" * 62)
print("[!] 跑完请再按一次 Ctrl-D，把这次 import 的模块清掉，再跑 main.py")
