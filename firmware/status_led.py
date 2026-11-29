# status_led.py — ESP32-WROOM 板载单色 LED（默认 GPIO2，无颜色，只分亮/灭）

try:
    import time
except Exception:                                    # pragma: no cover
    time = None

# 引脚/极性/模式不给就从 pinconfig 读，读不到用这里的兜底值
_DEF_ENABLE = 1
_DEF_MODE = "gpio"
_DEF_PIN = 2
_DEF_ACTIVE_LOW = 0
_DEF_COUNT = 1
_DEF_BRIGHTNESS = 16

# 这些名字都表示"灭"，其余一律表示"亮"
_OFF_NAMES = ("black", "off", "none", "")


def _p(name, default):
    # 从 pinconfig.py 读一项；读不到就用默认值
    try:
        import pinconfig
        return getattr(pinconfig, name, default)
    except Exception:
        return default


def _sleep_ms(ms):
    # 跨环境的睡眠：固件上是 time.sleep_ms，PC 上退回 time.sleep
    if time is None:
        return
    try:
        time.sleep_ms(int(ms))
        return
    except AttributeError:
        pass
    except Exception:
        return
    try:
        time.sleep(int(ms) / 1000.0)
    except Exception:
        pass


class StatusLed(object):
    # 普通单色板载灯：led.on() / led.off() / led.color("red")（非 black 就是亮）/ led.blink(3)
    def __init__(self, pin=None, active_low=None, mode=None, count=None,
                 brightness=None, enable=None, verbose=True):
        self.verbose = verbose
        self.enable = _p("LED_ENABLE", _DEF_ENABLE) if enable is None else enable
        self.mode = _p("LED_MODE", _DEF_MODE) if mode is None else mode
        self.pin_id = _p("LED_PIN", _DEF_PIN) if pin is None else pin
        self.active_low = _p("LED_ACTIVE_LOW", _DEF_ACTIVE_LOW) if active_low is None else active_low
        self.count = _p("LED_COUNT", _DEF_COUNT) if count is None else count
        self.brightness = _p("LED_BRIGHTNESS", _DEF_BRIGHTNESS) if brightness is None else brightness

        self.ok = False          # 灯到底能不能点
        self.error = None        # 不能点的原因（给人看的字符串）
        self.is_on = False       # 我们"以为"的当前状态
        self._pin = None         # machine.Pin 对象
        self._ws = None          # ws2812 模块（LED_MODE="ws2812" 时才有）

        # 模式归一化：enable=0 或 mode="off" 都当成不用灯
        if not self.enable:
            self.mode = "off"
        elif isinstance(self.mode, str):
            self.mode = self.mode.strip().lower()
        if self.mode == "off":
            self.error = "LED_ENABLE=0 / LED_MODE=off（不用灯）"
            return

        if self.pin_id is None:
            self.error = "LED_PIN 是 None（没写引脚）"
            return

        if self.mode == "ws2812":
            self._init_ws2812()
        else:
            if self.mode != "gpio":
                if verbose:
                    print("[灯] 不认识 LED_MODE=%r，按 'gpio' 处理（可选 gpio / ws2812 / off）"
                          % (self.mode,))
                self.mode = "gpio"
            self._init_gpio()

    # ---------------- 两种模式的初始化 ----------------
    def _init_gpio(self):
        try:
            from machine import Pin
        except Exception as e:
            self.error = "没有 machine.Pin (%s: %s)" % (type(e).__name__, e)
            return
        # 极性：active_low=1 时"灭"=高电平、"亮"=低电平
        self._off_v = 1 if self.active_low else 0
        self._on_v = 0 if self.active_low else 1
        try:
            self._pin = Pin(self.pin_id, Pin.OUT)
            if self._pin is None:
                # Pin() 返回空对象时必须老实说"不可用"，否则 ok=True 却永远不亮
                self._pin = None
                self.error = "GPIO%s 的 Pin 对象是空的（固件异常？）" % self.pin_id
                return
            self._write(self._off_v)         # 先灭，避免上电瞬间闪一下
            self.ok = True
        except Exception as e:
            self.error = "GPIO%s 建不了输出 (%s: %s)" % (self.pin_id, type(e).__name__, e)
            return
        if self.verbose:
            print("[灯] 板载单色灯就绪: GPIO%s %s（单色灯没有颜色，只分亮/灭）"
                  % (self.pin_id, "低电平点亮" if self.active_low else "高电平点亮"))
            print("[灯] 如果从头到尾都不亮，把 pinconfig.py 的 LED_ACTIVE_LOW 改成 %d 试试"
                  % (0 if self.active_low else 1))

    def _init_ws2812(self):
        try:
            import ws2812 as _ws
        except Exception as e:
            self.error = "LED_MODE=ws2812 但 ws2812.py 导不进来 (%s: %s)" % (type(e).__name__, e)
            return
        # ws2812.py 是懒初始化的，引脚/数量它自己从 pinconfig 读，这里不用再 setup
        try:
            if not _ws.available():
                self.error = "WS2812 不可用: %s" % _ws.last_error()
                return
        except Exception as e:
            self.error = "WS2812 初始化失败 (%s: %s)" % (type(e).__name__, e)
            return
        self._ws = _ws
        self.ok = True
        if self.verbose:
            print("[灯] WS2812 就绪: GPIO%s × %s 颗" % (self.pin_id, self.count))

    # ---------------- 底层写 ----------------
    def _write(self, v):
        if self._pin is None:
            return
        try:
            self._pin.value(v)
        except Exception:
            try:
                self._pin.value(v)          # 有些固件的写法不一样，再试一次
            except Exception:
                pass

    # ---------------- 对外接口 ----------------
    def on(self):
        # 点亮（单色灯就是"亮"；WS2812 用蓝色）
        if self._ws is not None:
            self.color("blue")
            return
        if not self.ok:
            return
        self._write(self._on_v)
        self.is_on = True

    def off(self):
        # 熄灭
        if self._ws is not None:
            try:
                self._ws.off()
            except Exception:
                pass
            self.is_on = False
            return
        if not self.ok:
            return
        self._write(self._off_v)
        self.is_on = False

    def color(self, name):
        # 单色灯：black/off = 灭，其它任何名字 = 亮。WS2812：按真实颜色显示
        lname = name.strip().lower() if isinstance(name, str) else ""
        if self._ws is not None:
            try:
                self._ws.lightup(getattr(self._ws, lname, self._ws.black))
                self.is_on = lname not in _OFF_NAMES
            except Exception:
                pass
            return
        if lname in _OFF_NAMES:
            self.off()
        else:
            self.on()

    def blink(self, times=1, on_ms=100, off_ms=100, color_name="blue"):
        # 闪 times 下，结束时一定是灭的；阻塞的（默认闪 3 下 = 0.6 秒）
        try:
            times = int(times)
        except Exception:
            times = 1
        for _ in range(max(0, times)):
            self.color(color_name)
            _sleep_ms(on_ms)
            self.off()
            _sleep_ms(off_ms)

    def describe(self):
        # 给人看的一行状态（启动日志用）
        if self.ok:
            return "GPIO%s %s" % (self.pin_id, "WS2812" if self._ws is not None else "单色灯")
        return "未启用(%s)" % (self.error or "未知原因")


class NullLed(object):
    # 什么都不做的灯。想彻底关掉又不想到处判断 None 时可以用
    ok = False
    is_on = False
    error = "已禁用"
    mode = "off"
    pin_id = None

    def on(self):
        pass

    def off(self):
        pass

    def color(self, name):
        pass

    def blink(self, times=1, on_ms=100, off_ms=100, color_name="blue"):
        pass

    def describe(self):
        return "已禁用"


def make_led(verbose=True):
    # 按 pinconfig.py 造一个灯。永远返回一个对象（不可用就是 NullLed），不会抛异常
    try:
        led = StatusLed(verbose=verbose)
    except Exception as e:
        if verbose:
            print("[灯] 初始化异常（不点灯，不影响运行）: %s: %s" % (type(e).__name__, e))
        return NullLed()
    if led.ok:
        return led
    if verbose:
        print("[灯] 不用灯: %s" % led.error)
    # 不用灯时也返回这个对象：它的 on/off 都是空操作，调用方不用判断 None
    return led


if __name__ == "__main__":
    # 单独运行 = 灯的自检：亮 1 秒 → 灭 1 秒 → 闪 3 下
    print("状态灯自检（Ctrl-C 停止）")
    l = StatusLed()
    print("状态: %s" % l.describe())
    if l.ok:
        for i in range(3):
            print("  第 %d 轮: 亮 1 秒" % (i + 1))
            l.on()
            time.sleep(1)
            print("           灭 1 秒")
            l.off()
            time.sleep(1)
        print("  闪 3 下（快闪）")
        l.blink(3, 120, 120)
        print("自检结束（灯应该是灭的）")
    else:
        print("灯不可用，自检结束")
