"""小米关节电机 CAN 驱动（精简自厂商 CyberGear MIT 模式示例「带全参数MIT.py」；命令码/参数索引见 docs/protocol.md）"""
import struct
try:                       # MicroPython >= 1.20 exposes CAN as machine.CAN
    from machine import CAN
except ImportError:        # older esp32 builds only have esp32.CAN
    from esp32 import CAN

MOTOR_STOP = 0x00
MOTOR_ENABLE = 0x01
ERROR_RESET = 0x03
GET_STATE = 0x04
MOTOR_CALIBRATION = 0x05
SYNCHRONOUS_CONTROL = 0x08
SET_POSITION_CMD = 0x09
SET_SPEED = 0x0A
SET_CURRENT = 0x0B
GET_POSITION = 0x0C
GET_SPEED = 0x0D
GET_CURRENT = 0x0E
GET_TOTAL_VOLTAGE = 0x0F
GET_TOTAL_CURRENT = 0x10
SET_CONFIG = 0x11
GET_CONFIG = 0x12
APPLY_CONFIG = 0x13
RESTORE_INITIAL_SETTING = 0x14

P_MOTOR_POLE_PAIRS = 1
P_PHASE_RESISTANCE = 2
P_PHASE_INDUCTANCE = 3
P_MECHANICAL_INERTIA = 4
P_ENCODER_DIRECTION = 5
P_ENCODER_ZERO_OFFSET = 6
P_CALIBRATION_VALID = 7
P_CALIBRATION_TEST_CURRENT = 8
P_CALIBRATION_MAX_VOLTAGE = 9
P_CONTROL_MODE = 10
P_CURRENT_RAMP_RATE = 11
P_VELOCITY_RAMP_RATE = 12
P_TRAJECTORY_MAX_VELOCITY = 13
P_TRAJECTORY_ACCELERATION = 14
P_TRAJECTORY_DECELERATION = 15
P_POSITION_LOOP_KP = 16
P_VELOCITY_LOOP_KP = 17
P_VELOCITY_LOOP_KI = 18
P_MAX_VELOCITY_LIMIT = 19
P_CURRENT_LIMIT = 20
P_CURRENT_LOOP_KP = 21
P_CURRENT_LOOP_KI = 22
P_CURRENT_LOOP_BANDWIDTH = 23
P_UNDER_VOLTAGE_PROTECTION = 24
P_OVER_VOLTAGE_PROTECTION = 25
P_OVER_SPEED_PROTECTION = 26
P_CAN_NODE_ID = 27
P_CAN_TIMEOUT = 28
P_TARGET_SYNC_ENABLE = 29

MODE_OPEN_LOOP_CURRENT = 0
MODE_CURRENT_LIMIT = 1
MODE_SPEED_CLOSED_LOOP = 2
MODE_SPEED_FEEDFORWARD = 3
MODE_POS_P = 4
MODE_POS_TRAJECTORY = 5

STATE_NAMES = ("初始状态", "菜单状态", "电机模式")

ERROR_BITS = ((30, "母线过压"), (29, "母线欠压"), (28, "电机超速"),
              (21, "驱动器综合故障"), (20, "VDS过流"), (19, "门极驱动"),
              (18, "欠压锁定"), (17, "过温关断"),
              (10, "A相过流"), (9, "B相过流"), (8, "C相过流"),
              (7, "过温预警"))


def error_names(code):
    return ",".join(name for bit, name in ERROR_BITS if code & (1 << bit))


class XiaomiMotor(object):
    def __init__(self, bus, motor_id=1, resp_timeout_ms=20, send_timeout_ms=50):
        self.bus = bus
        self.motor_id = motor_id & 0x0F
        self.resp_timeout_ms = resp_timeout_ms
        self.send_timeout_ms = send_timeout_ms
        self.last_error = None

    def _arb_id(self, cmd):
        return (cmd << 4) | self.motor_id

    def _drain(self):
        try:
            while self.bus.any():
                if self.bus.recv(list=None, timeout=0) is None:
                    break
        except Exception:
            return

    def _send(self, cmd, data=None):
        try:
            self.bus.send(list(data) if data else [],
                          self._arb_id(cmd),
                          timeout=self.send_timeout_ms,
                          extframe=False)
            return True
        except Exception as e:
            self.last_error = "send 0x%02X: %s" % (cmd, e)
            return False

    def _request(self, cmd, data=None, need=4):
        self._drain()
        if not self._send(cmd, data):
            return None
        try:
            msg = self.bus.recv(list=None, timeout=self.resp_timeout_ms)
        except Exception as e:
            self.last_error = "recv 0x%02X: %s: %s" % (cmd, type(e).__name__, e)
            return None
        if not msg:
            self.last_error = "recv 0x%02X timeout" % cmd
            return None
        d = msg[3]
        if need and (d is None or len(d) < need):
            self.last_error = "recv 0x%02X short (%s)" % (cmd, len(d) if d else 0)
            return None
        self.last_error = None
        return d

    @staticmethod
    def _f32(data):
        return struct.unpack('<f', bytes(data[:4]))[0]

    @staticmethod
    def _i32(data):
        return struct.unpack('<i', bytes(data[:4]))[0]

    def enable(self):
        return self._request(MOTOR_ENABLE, need=4) is not None

    def disable(self):
        return self._request(MOTOR_STOP, [0, 0, 0, 0, 0, 0, 0, 0], need=4) is not None

    def error_reset(self):
        return self._request(ERROR_RESET, need=4) is not None

    def get_state(self):
        d = self._request(GET_STATE, need=8)
        if d is None:
            return None, None
        return self._i32(d[0:4]), struct.unpack('<i', bytes(d[4:8]))[0]

    def set_current(self, amps):
        return self._send(SET_CURRENT, struct.pack('<f', float(amps)))

    def set_speed(self, rad_s):
        return self._send(SET_SPEED, struct.pack('<f', float(rad_s)))

    def set_position(self, rad):
        return self._send(SET_POSITION_CMD, struct.pack('<f', float(rad)))

    def sync(self):
        return self._send(SYNCHRONOUS_CONTROL)

    def get_position(self):
        d = self._request(GET_POSITION, need=4)
        return None if d is None else self._f32(d)

    def get_speed(self):
        d = self._request(GET_SPEED, need=4)
        return None if d is None else self._f32(d)

    def get_current(self):
        d = self._request(GET_CURRENT, need=4)
        return None if d is None else self._f32(d)

    def get_total_voltage(self):
        d = self._request(GET_TOTAL_VOLTAGE, need=4)
        return None if d is None else self._f32(d)

    def set_config(self, param_id, value, value_is_float=False):
        if value_is_float:
            vb = list(struct.pack('<f', float(value)))
        else:
            vb = list(struct.pack('<i', int(value)))
        d = self._request(SET_CONFIG, list(struct.pack('<i', int(param_id))) + vb, need=8)
        if d is None:
            return None
        return self._i32(d[0:4]), self._i32(d[4:8])

    def get_config(self, param_id, value_is_float=False):
        d = self._request(GET_CONFIG, list(struct.pack('<i', int(param_id))), need=8)
        if d is None:
            return None
        v = self._f32(d[4:8]) if value_is_float else self._i32(d[4:8])
        return self._i32(d[0:4]), v

    def apply_config(self):
        d = self._request(APPLY_CONFIG, need=4)
        return None if d is None else self._i32(d)


def test(motor_id=1):
    import time
    bus = CAN(0, tx=15, rx=13, baudrate=1000000, mode=CAN.NORMAL)
    m = XiaomiMotor(bus, motor_id=motor_id)
    print("CAN 就绪, 电机ID=%d" % motor_id)
    for i in range(50):
        pos = m.get_position()
        spd = m.get_speed()
        cur = m.get_current()
        print("pos=%s rad  spd=%s rad/s  cur=%s A  err=%s" % (pos, spd, cur, m.last_error))
        time.sleep_ms(100)


if __name__ == "__main__":
    test()
