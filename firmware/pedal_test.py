"""踏板两路 ADC 直读测试：绕过所有业务代码，只读 GPIO 原始值。

用法：Thonny 打开 → Run current script。Ctrl-C 停止。
顶部的开关用来做隔离实验（按提示改）：
  OIL_PIN=None      只读刹车一路 —— 排除"两路切换互相干扰"
  BRAKE_FIRST=True  先读刹车再读油门 —— 若锯齿跟着顺序走 = 固件通道切换 bug
"""
from machine import Pin, ADC
import time

OIL_PIN = 34
BRAKE_PIN = 35
BRAKE_FIRST = False

adcs = {}
if OIL_PIN is not None:
    adcs["oil"] = ADC(Pin(OIL_PIN))
    adcs["oil"].atten(ADC.ATTN_11DB)
    adcs["oil"].width(ADC.WIDTH_12BIT)
if BRAKE_PIN is not None:
    adcs["brake"] = ADC(Pin(BRAKE_PIN))
    adcs["brake"].atten(ADC.ATTN_11DB)
    adcs["brake"].width(ADC.WIDTH_12BIT)

print("油脚=%s 刹脚=%s 先读刹车=%s" % (OIL_PIN, BRAKE_PIN, BRAKE_FIRST))
print("格式: 油门=第2次读(第1次读)  刹车=第2次读(第1次读)，范围 0~4095")

while True:
    vals = {}
    order = ("brake", "oil") if BRAKE_FIRST else ("oil", "brake")
    for key in order:
        if key in adcs:
            a1 = adcs[key].read()
            a2 = adcs[key].read()
            vals[key] = (a2, a1)
        time.sleep_us(200)

    def f(v):
        return "--" if v is None else "%4d" % v

    o = vals.get("oil", (None, None))
    b = vals.get("brake", (None, None))
    print("油门=%s(%s)  刹车=%s(%s)" % (f(o[0]), f(o[1]), f(b[0]), f(b[1])))
    time.sleep_ms(200)
