# wheel_buttons.py — 方向盘 16 路按键读取（PCF8575 / I2C，SCL=GPIO23 SDA=GPIO22）

from pcf8575 import PCF8575

# 内置兜底映射（只在 pinconfig.py 里没有 pcf_dict 时才用）：引脚号 -> (短名, 中文名)
_DEFAULT_BUTTON_MAP = {
    0: ("Y", "Y键"),
    1: ("RD", "十字下"),
    2: ("RU", "十字右"),
    3: ("--", "未使用3"),
    4: ("--", "未使用4"),
    5: ("B", "B键"),
    6: ("X", "X键"),
    7: ("A", "A键"),
    8: ("XX", "BACK键"),
    9: ("FX", "左摇杆按下"),
    10: ("OO", "START键"),
    11: ("--", "未使用11"),
    12: ("--", "未使用12"),
    13: ("LU", "十字上"),
    14: ("LD", "十字左"),
    15: ("SJ", "右摇杆按下"),
}

try:
    from pinconfig import pcf_dict as _PCF_DICT
except Exception:
    _PCF_DICT = None


def _build_map():
    # 按 pinconfig.pcf_dict 生成完整 16 路映射；没列出的引脚显示成 '--'，不会 KeyError
    if _PCF_DICT is None:
        return dict(_DEFAULT_BUTTON_MAP)
    m = {}
    for p in range(16):
        v = _PCF_DICT.get(p)
        if v is None:
            m[p] = ("--", "未使用")
        elif isinstance(v, (tuple, list)):
            m[p] = (str(v[0]), str(v[1]))
        else:
            # 只给了名字：短名和说明用同一个，打印时会自动避免 "RY(RY)"
            m[p] = (str(v), str(v))
    return m


BUTTON_MAP = _build_map()
BUTTON_MAP_SOURCE = "pinconfig.pcf_dict" if _PCF_DICT is not None else "内置默认映射(CNC项目)"


class WheelButtons(object):
    def __init__(self, scl_id=None, sda_id=None, address=None, **kw):
        # 引脚/地址/频率全部来自 pinconfig.py；kw 透传给 PCF8575（例如 freq / verbose）
        if scl_id is None or sda_id is None:
            try:
                from pinconfig import I2C_SCL, I2C_SDA
                if scl_id is None:
                    scl_id = I2C_SCL
                if sda_id is None:
                    sda_id = I2C_SDA
            except Exception:
                if scl_id is None:
                    scl_id = 23
                if sda_id is None:
                    sda_id = 22
        # address 不传就是 None，PCF8575 会按 pinconfig 的 PCF_ADDR 决定扫不扫
        self.pcf = PCF8575(scl_id=scl_id, sda_id=sda_id, address=address, **kw)
        # 输入模式 = 把对应位写 1（弱上拉），写一次 0xFFFF 即可
        self.pcf.write_word(0xFFFF)
        self.raw = 0xFFFF       # 16 位原始值，bit=1 松开, bit=0 按下
        self.ok = True          # 本次读是否成功
        self.last_error = None  # 最近一次读失败的原因

    @property
    def address(self):
        # 当前实际使用的 I2C 地址（可能是自动扫出来的，也可能被 rescan 改过）
        return self.pcf.address

    def rescan(self):
        # 重新扫描地址（换板子/地址飘了时用）
        return self.pcf.rescan()

    def poll(self):
        # 读一次 16 路。返回 (raw, 按下的引脚列表)；读失败时沿用上一次的值
        try:
            self.raw = self.pcf.read_word()
            self.ok = True
        except Exception as e:
            self.ok = False
            self.last_error = e
        return self.raw, self.down_pins()

    def down_pins(self):
        # 当前按下的引脚号列表（低电平有效）
        raw = self.raw
        return [p for p in range(16) if not ((raw >> p) & 1)]

    def detail(self):
        # 每个按键的状态字符串，例如 '0:RY=0 1:RTDO=0 ...'（=1 表示按下）
        raw = self.raw
        out = []
        for p in range(16):
            v = 0 if ((raw >> p) & 1) else 1
            out.append("%d:%s=%d" % (p, BUTTON_MAP.get(p, ("--", ""))[0], v))
        return " ".join(out)

    @staticmethod
    def names(pins):
        # 把引脚号列表转成 '名称' 或 '名称(说明)' 列表
        out = []
        for p in pins:
            short, cn = BUTTON_MAP.get(p, ("P%d" % p, "未使用"))
            out.append(short if cn == short else "%s(%s)" % (short, cn))
        return out


if __name__ == "__main__":
    import time
    print("按键映射来源: %s" % BUTTON_MAP_SOURCE)
    b = WheelButtons()      # 引脚/地址/频率全部按 pinconfig.py
    print("PCF8575 就绪, 使用地址 0x%02X，开始扫描 16 路按键（Ctrl-C 停止）" % b.address)
    while True:
        raw, down = b.poll()
        print("addr=0x%02X raw=0x%04X ok=%s | %s | 按下: %s"
              % (b.address, raw, b.ok, b.detail(), b.names(down)))
        time.sleep_ms(100)
