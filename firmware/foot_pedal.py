"""脚踏板：两路 ADC 只读原始值（12bit read() 左移4位 = 0~65535）发 PC，标定/归一化全在 PC 端"""
from machine import Pin, ADC
import time


class PedalChannel(object):
    def __init__(self, name, pin_id):
        self.name = name
        self.pin_id = pin_id
        self.raw = 0
        self.adc = None
        if pin_id is not None:
            self.adc = ADC(Pin(pin_id))
            self.adc.atten(ADC.ATTN_11DB)
            self.adc.width(ADC.WIDTH_12BIT)

    def read(self):
        if self.adc is None:
            self.raw = 0
            return
        # 用 12bit read() 再左移 4 位（0~65535，和 read_u16 同一量程）：
        # 交付时原版驱动用的是 read()，自定义固件的 read_u16 在个别通道上可能有坑
        # （刹车 CH7 出现 0/65535 顶满两端的现象），换回原版 API 更稳。
        # 仍然读两次丢第一次：切通道后第一次转换是废的。
        self.adc.read()
        self.raw = self.adc.read() << 4

    def detail(self):
        return "%s=%d" % (self.name, self.raw)


class FootPedal(object):
    def __init__(self, oil_pin=None, brake_pin=None):
        self.oil = PedalChannel("油门", oil_pin)
        self.brake = PedalChannel("刹车", brake_pin)

    def used(self):
        return self.oil.pin_id is not None or self.brake.pin_id is not None

    def poll(self):
        self.oil.read()
        # 通道切换后给 SAR 的采样电容一点充电时间（高阻源没稳定时读数会顶到 0/65535）
        time.sleep_us(200)
        self.brake.read()

    def detail(self):
        return "%s %s" % (self.oil.detail(), self.brake.detail())
