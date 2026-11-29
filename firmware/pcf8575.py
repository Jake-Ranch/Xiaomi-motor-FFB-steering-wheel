from machine import I2C, Pin
import time

# 引脚/地址/频率的默认值也来自 pinconfig.py；读不到就退回 23/22/400k/自动扫描
try:
    from pinconfig import (I2C_SCL as _DEF_SCL, I2C_SDA as _DEF_SDA,
                           PCF_ADDR as _DEF_ADDR, PCF_FREQ as _DEF_FREQ)
except Exception:
    _DEF_SCL, _DEF_SDA, _DEF_ADDR, _DEF_FREQ = 23, 22, None, 400000

# PCF8575 的 7 位地址固定是 0x20~0x27（由 A2/A1/A0 三个脚决定）
ADDR_MIN = 0x20
ADDR_MAX = 0x27


def scan_pcf8575(i2c, rounds=5, gap_ms=20, verbose=True):
    # 扫 rounds 轮投票取多数：A0/A1/A2 悬空时地址会乱跳，单次扫描可能只扫到"这一次恰好"的地址
    # 返回 (address, unstable, history)；0x20~0x27 内一个设备都没扫到就 raise OSError
    history = []
    votes = {}
    for _ in range(rounds):
        try:
            found = i2c.scan()
        except Exception as e:
            found = []
            if verbose:
                print("  [I2C] scan 异常:", e)
        history.append(sorted(found))
        for a in found:
            if ADDR_MIN <= a <= ADDR_MAX:
                votes[a] = votes.get(a, 0) + 1
        time.sleep_ms(gap_ms)

    if verbose:
        for k, h in enumerate(history):
            print("  [I2C] 第%d次扫描: %s" % (k + 1, [hex(a) for a in h]))

    if not votes:
        others = sorted(set(a for h in history for a in h))
        raise OSError(
            "PCF8575 没找到(扫了%d轮, 地址要在 0x%02X~0x%02X). 总线上扫到的: %s. "
            "查: 共地 / SCL-SDA 是否接反 / VCC 是否3V3 / A0-A2 必须接死不能悬空"
            % (rounds, ADDR_MIN, ADDR_MAX, [hex(a) for a in others]))

    # 出现次数最多者胜；次数相同时取地址小的，保证结果确定
    best = None
    best_n = -1
    for a in sorted(votes):
        if votes[a] > best_n:
            best = a
            best_n = votes[a]

    unstable = len(set(tuple(h) for h in history)) > 1
    if verbose and unstable:
        print("  [I2C] !!! 地址不稳! 多轮扫描结果有变化, 出现过 %s"
              % [hex(a) for a in sorted(votes)])
        print("  [I2C] !!! 本次选出现最多的 %s; 这通常是 A0/A1/A2 悬空或虚焊, 请接死"
              % hex(best))
    return best, unstable, history


class PCF8575:
    # 默认值全来自 pinconfig.py，一般直接 PCF8575() 即可；address=None = 自动扫描总线
    def __init__(self, scl_id=_DEF_SCL, sda_id=_DEF_SDA, address=_DEF_ADDR,
                 freq=_DEF_FREQ, scan_rounds=5, verbose=True, auto_rescan=True):
        self.i2c = I2C(0, scl=Pin(scl_id), sda=Pin(sda_id), freq=freq)
        self.verbose = verbose
        self.auto_rescan = auto_rescan
        self.scan_rounds = scan_rounds
        self.scanned = False        # 地址是不是自动扫出来的
        self.unstable = False       # 扫描时地址稳不稳

        if address is None:
            # ---- 根据 scan 自动填 address ----
            if verbose:
                print("[PCF8575] address=None, 开始自动扫描总线...")
            address, self.unstable, _ = scan_pcf8575(
                self.i2c, rounds=scan_rounds, verbose=verbose)
            self.scanned = True
            if verbose:
                print("[PCF8575] 自动使用地址 0x%02X" % address)
        self.address = address

        self.port_state = 0xFFFF  # 默认所有引脚为高电平(输入模式, 弱上拉)
        self.write_word(self.port_state)  # 初始化所有引脚

    def rescan(self, quiet=False):
        # 重新扫描总线并更新 self.address。返回新地址（扫不到会 raise OSError）
        addr, unstable, _ = scan_pcf8575(
            self.i2c, rounds=self.scan_rounds,
            verbose=(self.verbose and not quiet))
        self.address = addr
        self.unstable = unstable
        self.scanned = True
        return addr

    def _rescan_on_error(self):
        # 读写出错时重扫一次地址：变了就告警并返回 True 让调用方重试，扫不到返回 False
        old = self.address
        try:
            new, _, _ = scan_pcf8575(self.i2c, rounds=2, verbose=False)
        except OSError:
            return False
        self.address = new
        if new != old:
            print("[PCF8575] 地址从 0x%02X 变成了 0x%02X —— "
                  "A0/A1/A2 接触不良/悬空, 务必接死!" % (old, new))
        return True

    def write_word(self, value):
        # 写入16位数据到PCF8575（value: 0x0000-0xFFFF）
        self.port_state = value & 0xFFFF
        data = bytes([self.port_state & 0xFF, (self.port_state >> 8) & 0xFF])
        try:
            self.i2c.writeto(self.address, data)
        except OSError:
            # 地址飘了会 ENODEV：重扫地址再写一次（还失败就抛出）
            if not (self.auto_rescan and self._rescan_on_error()):
                raise
            self.i2c.writeto(self.address, data)

    def read_word(self):
        # 从PCF8575读取16位数据（返回 0x0000-0xFFFF）
        try:
            data = self.i2c.readfrom(self.address, 2)
        except OSError:
            if not (self.auto_rescan and self._rescan_on_error()):
                raise
            data = self.i2c.readfrom(self.address, 2)
        return data[0] | (data[1] << 8)

    def pin_mode(self, pin, mode):
        # 设置引脚模式 (仅软件设置，实际为准双向IO)：mode 0=输出, 1=输入
        if mode:  # 输入模式
            self.port_state |= (1 << pin)
        else:     # 输出模式
            self.port_state &= ~(1 << pin)
        self.write_word(self.port_state)

    def digital_write(self, pin, value):
        # 设置输出引脚电平 (pin 0-15, value 0=低电平, 1=高电平)
        if value:
            self.port_state |= (1 << pin)
        else:
            self.port_state &= ~(1 << pin)
        self.write_word(self.port_state)

    def digital_read(self, pin):
        # 读取输入引脚电平 (pin 0-15)，返回 0=低电平 / 1=高电平
        value = self.read_word()
        return (value >> pin) & 0x01

    def toggle_pin(self, pin):
        # 翻转指定引脚电平 (pin 0-15)
        self.port_state ^= (1 << pin)
        self.write_word(self.port_state)


if __name__ == '__main__':
    # 不传参数 = 引脚/地址/频率全部按 pinconfig.py 来
    pcf = PCF8575()
    print("实际使用地址: 0x%02X (scl=%d sda=%d)" % (pcf.address, _DEF_SCL, _DEF_SDA))

    # 全部设为输入
    for pin in range(16):
        pcf.pin_mode(pin, 1)

    while 1:
        for pin in range(16):
            state = pcf.digital_read(pin)
            print(f"Pin {pin} state: {state}")
        time.sleep_ms(100)
        print('>>')
