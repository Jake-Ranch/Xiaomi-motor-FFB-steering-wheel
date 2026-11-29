# pinconfig.py — 方向盘【唯一配置文件】：换引脚 / 调手感只改这一个文件，然后只上传这一个文件

# ---- 一、小米关节电机 CAN ----
CAN_ID = 0
CAN_TX = 15
CAN_RX = 13
CAN_BAUD = 1000000
MOTOR_ID = 1            # 电机 CAN 节点 ID（改过 ID 请同步）
MOTOR_CURRENT_LIMIT = 10.0   # 电机自身电流限制(A，参数20)：反打方向盘的能量回馈可能触发
                             # 过流/母线过压保护，开机时写进电机，多一层保险（≥ MAX_CURRENT）

# ---- 二、PCF8575 按键扩展（I2C）----
I2C_SCL = 23            # 接反的典型症状：16 路按键全是 1（读不到按下），那就对调下面两行
I2C_SDA = 22
PCF_ADDR = None         # None = 自动扫描总线(0x20~0x27)；挂多块 PCF8575 时必须写死(如 0x21)
PCF_FREQ = 400000       # 杜邦线长/上拉弱时改成 100000 更稳
pcf_dict = {
    0: 'RY',            # 右 黄
    1: 'RTDO',          # 右 拇指下
    2: 'RTUP',          # 右 拇指上
    3: 'RTUPOUT',       # 右 拇指外
    4: 'RTOP',          # 右 上
    5: 'RW',            # 右 白
    6: 'RB',            # 右 黑
    7: 'RR',            # 右 红
    8: 'LR',            # 左 红
    9: 'LB',            # 左 黑
    10: 'LW',           # 左 白
    11: 'LTOP',         # 左 上
    12: 'LTUPOUT',      # 左 拇指外
    13: 'LTUP',         # 左 拇指上
    14: 'LTDO',         # 左 拇指下
    15: 'LY',           # 左 黄
}
pc_button_rename = {}   # 留空 = 原样发送 pcf_dict 的名字；PC 端 btn_map.txt 必须有这些名字

# ---- 三、运行 / 调试开关 ----
USE_MODE = 1        # 1=正常（使能电机并输出力矩）  0=只打印按键和角度，绝不驱动电机
USE_SYNC = 0        # set_current 之后是否再补一条同步命令(0x08)；电机完全不动就改成 1
PRINT_CURRENT = 1   # 打印时顺便读一次电机实际电流（多一次 CAN 往返，10Hz 毫无压力）

# ---- 四、手感参数（弹簧 + 阻尼）—— PID 主要就调这一段 ----
TARGET_ANGLE_DEG = 0.0  # 目标角度(度)。0 = 自动回中
DIR_SIGN = 1            # 方向：+1 / -1。往左打死时电机同向推 = 反向，改成 -1
K_SPRING = 0.010        # 弹簧刚度 A/度（0.010 → 偏10度=0.10A  偏30度=0.30A）
K_DAMPER = 0.0010       # 阻尼系数 A/(度/秒)（越大越"黏"，越不容易过冲/振荡）
K_INT = 0.0             # 积分项 A/(度·秒)：抵消恒定负载造成的固定偏差，默认关闭
INT_LIMIT = 200.0       # 积分累积上限（防积分饱和）
DEAD_ZONE_DEG = 1.0     # 误差死区(度)：正中间附近不发力，避免原地嗡嗡抖
MAX_CURRENT = 3.0       # 力矩电流限幅(A) —— 安全上限，先小后大
EMA_ALPHA = 0.5         # 电流低通滤波（1.0=不滤，0.3=滤得狠更稳但更"肉"）
FRICTION_COMP = 0.0     # 静摩擦补偿(A)：能让小误差也动起来，但容易在零点抖

# ---- 五、安全参数 ----
MAX_WHEEL_SPEED_DPS = 600.0   # 方向盘转速上限(度/秒)，超过就额外加反向阻尼
SPEED_DAMP_GAIN = 0.010       # 超速阻尼增益 A/(度/秒)
SOFT_START_MS = 1500          # 上电后 N 毫秒内力矩从 0 渐变到满值（防止"啪"地甩到中间）

# ---- 六、零点 / 通信 / 打印 ----
ZERO_RAD_MANUAL = None  # 填标定好的机械零点(rad)就不必每次上电重采
ZERO_SAMPLE_N = 20      # 上电采零点的采样次数
READ_TIMEOUT_MS = 20    # 单次 CAN 读超时(ms)。太大→掉线时卡死；太小→正常读也可能超时
PRINT_INTERVAL_MS = 100 # 打印间隔(ms)，10Hz；读不到角度立刻把力矩归零，无需失败阈值

# ---- 七、PC 通讯（UART2 → USB转TTL → 电脑）----
# 接线：GPIO17(TX)→转换器 RX   GPIO16(RX)←转换器 TX，必须共地；USB 口留给 REPL 打印
PC_ENABLE = 1           # 0 = 完全不启用 PC 通讯（只跑本地力控）
UART_ID = 2             # UART2
UART_TX = 17            # ESP32 往外发 -> 接转换器的 RX（收不到数据就和 UART_RX 对调）
UART_RX = 16            # ESP32 往里收 <- 接转换器的 TX
UART_BAUD = 115200      # 必须和 PC 端 btn_map.txt 里的 baudrate 一致
PC_SEND_INTERVAL_MS = 20  # 发给 PC 的间隔(ms)。20ms = 50Hz（约 22% 带宽）
REPL_PRINT = 1            # 1 = USB 口继续打人话（[状态]/[按键]），方便调试
BUTTON_POLL_MS = 5        # 按键扫描间隔(ms)。5ms=200Hz，当手柄用才够跟手
VIB_MODE = "kick"       # "kick"（突然发力）/ "offset"（按比例叠加）
VIB_FORCE = 1.2         # A。kick 模式的力度（会被 MAX_CURRENT 总限幅）
VIB_THRESHOLD = 0.05    # 0~1。小于它就当"没震"，防止手柄漂移导致方向盘一直偏
VIB_RAMP_MS = 0         # ms。kick 的上冲时间：0 = 立刻（最"突然"），50 = 柔和一点
VIB_SIGN = 1            # 方向反了就改成 -1
VIB_GAIN = 1.5          # 只给 offset 模式用：A，收到 <V,1.0,0.0> 时叠 1.5A
VIB_MAX = 2.0           # offset 模式的单向上限（最终还会被 MAX_CURRENT 总限幅）
VIB_TIMEOUT_MS = 200    # PC 静默超过这么久就自动停震
PC_TARGET_TIMEOUT_MS = 0  # 0 = 不自动回中；填 300 = PC 静默 300ms 后自动恢复回中(角度0)
PC_CFG_ACCEPT = 1       # 是否允许 PC 用 <CFG,...> 在线改参数（0 = 完全忽略 <CFG>）
PC_CFG_PERSIST = 1      # 1 = 固化（推荐）；0 = 只改运行值、不写 flash（老行为）
PC_CFG_FILE = "wheel_cfg.txt"   # 固化文件名（PC 端不用动）

# ---- 八、脚踏板（两路 ADC 只读原始值 0~65535 发 PC；标定/归一化全在 PC 端）----
# 接线：踏板 VCC→3V3（千万别接 5V）  GND→GND（必须共地）  OUT→GPIO34(油门)/GPIO35(刹车)
# 标定：PC 端 GUI 点【🎯 踏板标定】，结果存在 PC 的 btn_map.txt（每次启动自动读取，含 10% 阈值）
PEDAL_ENABLE = 1        # 1=启用踏板  0=完全不读 ADC，遥测帧里原始值固定发 0
PEDAL_OIL_PIN = 34      # 油门：GPIO34 (ADC1_CH6)。填 None = 这一路不用
PEDAL_BRAKE_PIN = 35    # 刹车：GPIO35 (ADC1_CH7)。填 None = 这一路不用

# ---- 九、状态灯（板载 LED，可选 WS2812）----
# 这是 ESP32-WROOM：没有 WS2812（那是 ESP32-S3 的 GPIO48），默认用普通单色板载灯
LED_ENABLE = 1          # 0 = 完全不用灯（所有点灯调用都变成空操作，不会报错）
LED_MODE = "gpio"       # "gpio"（单色，默认）/ "ws2812"（自接彩灯）/ "off"（不用灯）
LED_PIN = 2             # 板载蓝灯的脚。多数 ESP32-WROOM 开发板就在这里
LED_ACTIVE_LOW = 0      # 低电平点亮才改成 1。**灯一直不亮就先把这个改成 1 试**
LED_COUNT = 1           # WS2812 灯珠数量（gpio 模式忽略）
LED_BRIGHTNESS = 16     # WS2812 亮度 0~255（gpio 模式忽略）

# ---- 十、ADS1015 外部 ADC（留作参考，当前用不到）----
# 本项目用 ESP32 内置 ADC（foot_pedal.py，GPIO34/35），下面几项保持默认即可
ADS_ENABLE = 0          # 0 = 不用外置 ADC（保持 0）
ADS_ADDRESS = 0x48      # ADS1015 的 I2C 地址（复用 I2C_SCL / I2C_SDA）
ADS_CH_OIL = 2          # 油门接在哪个通道 (0~3)
ADS_CH_BRAKE = 3        # 刹车接在哪个通道 (0~3)
