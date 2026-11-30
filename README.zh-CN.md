<div align="center">
  <img src="docs/images/banner.png" alt="小米关节电机力反馈方向盘" width="100%">
</div>

<h1 align="center">小米关节电机 力反馈方向盘</h1>

<p align="center">
  <b>用小米机器人关节电机（CAN 总线）+ ESP32 做的直驱力反馈方向盘。</b><br>
  ESP32 固件（MicroPython） · Windows 配置上位机 · 弹簧+阻尼自动回中 · 游戏震动实时回传成力反馈
</p>

<p align="center">
  <a href="LICENSE"><img alt="软件许可 MIT" src="https://img.shields.io/badge/software-MIT-22c55e.svg"></a>
  <a href="LICENSES/CERN-OHL-W-2.0.txt"><img alt="硬件许可 CERN-OHL-W-2.0" src="https://img.shields.io/badge/hardware-CERN--OHL--W--2.0-e11d48.svg"></a>
  <a href="LICENSES/CC-BY-4.0.txt"><img alt="文档许可 CC BY 4.0" src="https://img.shields.io/badge/docs-CC%20BY%204.0-db2777.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab.svg">
  <img alt="MicroPython" src="https://img.shields.io/badge/firmware-MicroPython-2f8f6f.svg">
  <img alt="Windows 10/11" src="https://img.shields.io/badge/host-Windows%2010%2F11-0078d6.svg">
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b>
</p>

---

> **一句话** —— ESP32 通过 CAN 让关节电机工作在**电流（力矩）模式**，跑一个「弹簧 + 阻尼」闭环，
> 方向盘就有了可调的重量和自动回中；角度、踏板、16 个按键以 50 Hz 送到电脑，上位机把它变成一个
> **Xbox 360 虚拟手柄**，游戏里的震动再回传给电机，变成真力反馈。
>
> **状态**：v1.3.0，在**一台实机**上验证通过。日常跑模拟器够稳，但只有这一套参考硬件——
> 电机型号、减速比、盘体惯性不同，参数一定要自己重调。界面和固件日志目前是**中文**的。

<div align="center">
  <img src="docs/images/build-front.jpg"
       alt="实机：CNC 切割按键面板 + 3D 打印握把 + 后方 CAN 关节电机"
       width="88%">
  <br>
  <sub><b>参考实机。</b>CNC 切割按键面板（8 个金属按钮 + 旋钮编码器）、3D 打印握把、盘后拨片，
  电机通过机加工支架直连盘体。<em>照片：作者本人，CC BY 4.0。</em></sub>
</div>

<details>
<summary><b>目录</b></summary>

- [为什么做这个](#为什么做这个)
- [它能干什么](#它能干什么)
- [工作原理](#工作原理)
- [参考实机](#参考实机)
- [需要哪些硬件](#需要哪些硬件)
- [引脚分配](#引脚分配)
- [快速上手](#快速上手)
  - [1. 烧 MicroPython（带 CAN）](#1-烧-micropython带-can)
  - [2. 上传固件](#2-上传固件)
  - [3. 接线](#3-接线)
  - [4. 安装上位机](#4-安装上位机)
  - [5. 第一次上电与标定](#5-第一次上电与标定)
- [目录结构](#目录结构)
- [30 秒看懂串口协议](#30-秒看懂串口协议)
- [调参速查表](#调参速查表)
- [打包成独立 exe](#打包成独立-exe)
- [常见问题](#常见问题)
- [已知限制与路线图](#已知限制与路线图)
- [参与贡献](#参与贡献)
- [许可证](#许可证)
- [致谢与第三方](#致谢与第三方)
- [安全须知](#安全须知)

</details>

---

## 为什么做这个

商业直驱方向盘贵过一辆二手车；便宜的路子是步进电机 + 同步带——但步进电机**没有力矩模式**，
所谓"手感"只能靠位置误差一层层糊出来。

机器人关节电机把这个问题解决掉了：它是真正的伺服，自带编码器、自带 CAN 接口，而且提供
**直接电流（力矩）控制**。给它一个电流，盘体就以相应的力顶你的手。于是「弹簧+阻尼」这种真正的
力反馈闭环只要两百行代码，不用自己设计减速箱、不用驱动器、不用同步带。

这个仓库就是这套思路的完整实现：固件、上位机、协议、标定流程，以及把"桌面原型"变成"能天天跑"
路上踩过的坑（内存天花板、CAN 时序、ADC 幽灵读数）的完整记录。

## 它能干什么

| | 功能 | 说明 |
|---|---|---|
| 🎯 | **真正的力矩反馈** | 电机跑电流模式，力与角度误差成正比，不是伪造的位置目标 |
| 🌀 | **弹簧 + 阻尼自动回中** | `K_SPRING` 调重量、`K_DAMPER` 压振荡，可选积分项与静摩擦补偿 |
| 📐 | **力量曲线编辑器** | 最多 12 个「角度 → 电流」点，打到限位附近会像真车一样变沉 |
| 🕹️ | **Xbox 360 虚拟手柄** | `vgamepad` + ViGEmBus，任何认 XInput 的游戏直接识别 |
| 📳 | **游戏震动 → 力反馈** | 游戏震动以 XInput 通知形式到达，归一化后发 `<V,左,右>` 给电机 |
| 🎛️ | **16 个实体按键** | PCF8575 I²C 扩展，通过一个文本文件映射到 14 个 XUSB 键 |
| 🦶 | **双路模拟踏板** | 油门 GPIO34 / 刹车 GPIO35，原始值送电脑，标定和归一化全在 PC |
| 🔥 | **热重载** | 改 `host/btn_map.txt` 存盘即生效，不用重启程序 |
| 💾 | **参数断电不丢** | `<CFG,…>` 会把白名单参数写进 ESP32 的 `wheel_cfg.txt` |
| 🧠 | **下发回读校验** | 遥测帧回传"正在生效"的 `K_SPRING`/`MAX_CURRENT`，滑块有没有真生效一眼看出 |
| 🛡️ | **安全保护** | 电流限幅、超速阻尼、1.5 秒软启动、电机报错自动复位、PC 掉线自动停震 |
| 🖥️ | **纯串口模式** | 只看遥测/调参时不建虚拟手柄，连 ViGEmBus 都不用装 |

## 工作原理

```mermaid
flowchart LR
    subgraph RIG["方向盘本体"]
        MOT["小米关节电机<br/>24V · CAN 1 Mbit/s"]
        BTN["16 个按键<br/>PCF8575 · I²C"]
        PED["油门 / 刹车<br/>GPIO34 / GPIO35"]
        LED["状态灯<br/>GPIO2"]
    end

    ESP["ESP32-WROOM<br/>MicroPython 固件"]
    PC["Windows 上位机<br/>host/config_gui.py"]
    GAME["游戏 / 模拟器"]

    BTN -- "I²C" --> ESP
    PED -- "ADC" --> ESP
    LED --> ESP
    MOT <-- "CAN：使能、模式、电流、位置" --> ESP
    ESP -- "UART2 · 115200 8N1<br/>&lt;角度,力矩,电流,转速,油门,刹车,...&gt; 50Hz" --> PC
    PC -- "&lt;V,L,R&gt; · &lt;CFG,...&gt; · &lt;T,度&gt; · &lt;FCURVE,...&gt;" --> ESP
    PC -- "Xbox 360 手柄" --> GAME
    GAME -- "震动" --> PC
```

1. **读盘体**：`xiaomi_motor.py` 用 `0x0C` 读绝对位置、`0x0D` 读转速，弧度转角度，乘 `DIR_SIGN`。
2. **闭环出力**：`err = TARGET_ANGLE − pos`，`torque = K_SPRING·err − K_DAMPER·spd`，中间有死区、
   EMA 滤波、静摩擦补偿，最后按 `MAX_CURRENT` 硬限幅，用 `0x0B`（设电流）下给电机。
3. **上报状态**：50 Hz 拼一行——角度、力矩、实测电流、转速、踏板、原始 ADC、当前生效的调参值、
   按下的按键名。
4. **变成手柄**：上位机把角度映射到左摇杆、踏板映射到扳机、按键映射到 XUSB 键，创建虚拟 Xbox 手柄。
5. **感受路面**：游戏请求震动时，上位机把 XInput 原始值归一化到 `0.0–1.0` 发 `<V,左,右>`；固件
   叠加一个电流"kick"或按比例偏置，200 ms 收不到新帧自动停—**PC 崩了也不会让方向盘一直震**。

最核心的设计取舍是：**ESP32 只干实时的事**。标定、归一化、曲线、界面全放在 PC 端，原因是
ESP32-WROOM 跑 MicroPython **干净开机可用堆只有约 100 KB**，而本固件的开机路径已经吃掉约 56 KB，
单个模块的编译峰值能到 80 KB。具体实测数据与由此推出的编码规矩见
[`docs/architecture.md`](docs/architecture.md#the-memory-budget)。

## 参考实机

<p align="center">
  <img src="docs/images/build-motor.jpg"
       alt="关节电机、机加工铝支架，以及手工压接的 JST 线束"
       width="70%">
  <br>
  <sub>电机一侧：机加工铝支架、铜柱撑起按键面板、手工压接的 JST 线束。
  <em>照片：作者本人，CC BY 4.0。</em></sub>
</p>

盘体和电机之间**没有同步带、没有减速箱、也没有独立驱动器**——这就是用关节电机的意义。
这套参考实机由这几层组成：

| 层 | 是什么 | 说明 |
|---|---|---|
| 盘体 | 3D 打印握把 + CNC 切割按键面板 | 8 个金属按钮、旋钮编码器、盘后拨片 |
| 按键 | 16 个逻辑按键 | 经 PCF8575 I²C 扩展扫描，名字定义在 `pinconfig.pcf_dict` |
| 支架 | 机加工铝支架 | 固定电机并装到台架上，铜柱撑起面板 |
| 驱动 | 关节电机直驱 | 电机轴就是方向盘轴 |
| 线束 | 手工压接、JST 端子 | 按键、踏板、USB-TTL 链路，外面套编织网管 |
| 踏板 | 两路模拟踏板 | 照片里盘体下方那两个，接 GPIO34/35 |

因为是**直驱**，你给盘体的每一次磕碰都会传到电机上——让别人试驾前先读一遍[安全须知](#安全须知)，
并把 `MOTOR_CURRENT_LIMIT` 保持在 `MAX_CURRENT` 之上。

外壳的 CAD 还没有公开；等定稿后会按硬件许可证补进仓库（见 [`LICENSING.md`](LICENSING.md)）。

## 需要哪些硬件

| 部件 | 要求 | 备注 |
|---|---|---|
| 主控 | **ESP32-WROOM-32** 开发板 | 别照着 ESP32-S3 的教程做：本项目用的是 WROOM 内置 TWAI CAN 控制器 + 普通 GPIO 状态灯 |
| 电机 | 小米/CyberGear 类 **CAN 关节电机**，24 V | 厂商手册标称约 13 A / 32 N·m；只要命令集一致，别的型号也能用 |
| CAN 收发器 | 3.3 V，如 SN65HVD230 / TJA1050（注意电平） | ESP32 只有 CAN 控制器，**没有**物理层 |
| 电源 | 电机 24 V（≥10 A），ESP32 5 V | **先给 ESP32 上电，再给电机上电**，顺序反了会"有角度没力" |
| 按键 | 16 个轻触开关 | 一端接 PCF8575 的 IO，一端接地 |
| 踏板 | 2 路电位器/霍尔踏板，**3.3 V 供电** | 千万不要 5 V，GPIO34/35 只能 3.3 V |
| USB-TTL | 任意 3.3 V 电平转换器 | 把 ESP32 的 UART2 接到电脑；ESP32 的 USB 口留给 REPL |

强烈建议：CAN 总线**两端各一个 120 Ω 终端电阻**。台面上短线下有时不接也能跑，然后某天开始偶发报错。

接线图与物料清单见 [`hardware/README.md`](hardware/README.md)。

## 引脚分配

所有引脚都在这一个文件里：[`firmware/pinconfig.py`](firmware/pinconfig.py)。改引脚只改它，然后
**只上传这一个文件**。

| GPIO | 功能 | 方向 | 备注 |
|---:|---|---|---|
| 15 | CAN TX | 输出 | → 收发器 TXD |
| 13 | CAN RX | 输入 | ← 收发器 RXD |
| 23 | I²C SCL | 输出 | PCF8575，400 kHz（线长就降到 100 kHz） |
| 22 | I²C SDA | 双向 | 如果 16 个键全读 `1`，先对调 SCL/SDA——这是最常见的接线错误 |
| 17 | UART2 TX | 输出 | → USB-TTL 的 **RX** |
| 16 | UART2 RX | 输入 | ← USB-TTL 的 **TX** |
| 34 | 油门 ADC | 输入 | ADC1_CH6，只输入脚 |
| 35 | 刹车 ADC | 输入 | ADC1_CH7，只输入脚 |
| 2 | 状态灯 | 输出 | 板载灯；一直不亮就把 `LED_ACTIVE_LOW` 改成 1 |

避开 GPIO 6–11（接 flash）、0/2/12/15（strapping 脚）、4/14/25/26/27（ADC2，开了 Wi-Fi 就废）。

## 快速上手

### 1. 烧 MicroPython（带 CAN）

固件需要一个在 ESP32 上暴露 CAN 的 MicroPython。官方 ≥ 1.20 用 `machine.CAN`，2022 年前后的
自定义构建用 `esp32.CAN`——两种都能跑，`main.py` / `xiaomi_motor.py` 里先试 `machine` 再回退。

```bash
python -m pip install esptool
# 先下载 ESP32（不是 S3/C3）的 MicroPython .bin，然后：
esptool.py --chip esp32 --port COM5 erase_flash
esptool.py --chip esp32 --port COM5 --baud 460800 write_flash -z ^
    0x1000  bootloader.bin ^
    0x8000  partition-table.bin ^
    0x10000 micropython.bin
```

> 三个偏移是 ESP32 的标准布局；如果你用的是合并镜像（很多 release 页给的是单个 `.bin`），
> 按那个页面自己的命令写，不要套用这里的偏移。

### 2. 上传固件

真正需要上传的是这 11 个文件，其中 `pinconfig.py` 是你以后最常改的：

```bash
cd firmware
python -m pip install mpremote
mpremote connect COM5 fs cp pinconfig.py :pinconfig.py
```

其余十个文件对每个文件重复一次 `fs cp 文件 :文件`，或者干脆用 Thonny：把文件面板里的文件拖到
板子上，效果一样。想看开机日志就 `mpremote connect COM5 repl`。

十一个运行文件是：`pinconfig.py`、`main.py`、`xiaomi_motor.py`、`wheel_buttons.py`、
`pcf8575.py`、`uart_link.py`、`cfg_store.py`、`foot_pedal.py`、`status_led.py`、
`memcheck.py`、`uart_selftest.py`。剩下的 `pedal_test.py`、`tools.py` 是可选的诊断/参考脚本，
不传也能跑。

### 3. 接线

按 [`hardware/README.md`](hardware/README.md) 来，要点：

- **CAN**：ESP32 TX(15)/RX(13) → 收发器 → `CAN_H`/`CAN_L` → 电机；两端 120 Ω；必须共地；
  电机节点 ID 要和 `MOTOR_ID` 对上（默认 `1`）。
- **按键**：PCF8575 挂 SDA 22 / SCL 23，每个开关接在扩展板 IO 与 GND 之间，地址自动扫描
  （`0x20`–`0x27`）。
- **踏板**：中点（信号）→ GPIO34/35，供电 3V3 与 GND 和 ESP32 共；有噪声就在信号对地并 100 nF。
- **上位机链路**：UART2（17/16）→ USB-TTL → 电脑，**共地**，注意 TX 接 RX 交叉。

### 4. 安装上位机

```powershell
# 只做一次：装 ViGEmBus 驱动（要虚拟手柄/力反馈就必须装）
#   https://github.com/nefarius/ViGEmBus/releases

cd host
python -m pip install -r requirements.txt
python launcher.py            # 或者直接双击 run_gui.bat
```

界面打开时是**纯串口模式**：选好 COM 口，点【🔌 连接串口】，底部的遥测行应该开始 50 Hz 跳动
（角度 / 力矩 / 实测电流 / 转速 / 按键）。确认没问题再点【▶ 启动 Gamepad】把方向盘交给游戏——
串口是独占的，两种模式不能同时开。

> 不想开界面也可以：`python gamepad_mapper.py` 是命令行版映射器；
> `python serial_monitor.py --scan` 是排查"到底哪个口在说话"最快的办法。

### 5. 第一次上电与标定

1. **把方向盘摆正、松手**，再上电。固件会采样 20 次（此时红灯亮）作为零点。不想每次都摆正，
   就把串口打印的 `zero=… rad` 填进 `pinconfig.ZERO_RAD_MANUAL`。
2. **上电顺序**：先给 ESP32 5 V，等到灯/`[状态]` 打印正常，**再给电机 24 V**。反过来会
   "角度能读、但电机不出力"——这是实测结论，不是玄学。
3. **标定踏板**（约 30 秒）：界面 →【🎯 踏板标定】→ 脚离开、点【开始采集】→ 踩到底、
   再点【开始采集】→【保存】。结果写进 `host/btn_map.txt`，**不会**下发给 ESP32
   （归一化在 PC 端做）。
4. **从小电流开始**：`MAX_CURRENT = 3 A`、`USE_MODE = 1`。要加 `K_SPRING` 就同时加
   `MAX_CURRENT`，见下面的速查表。

完整流程见 [`docs/calibration.md`](docs/calibration.md) 与 [`docs/tuning.md`](docs/tuning.md)。

## 目录结构

```
Xiaomi-motor-FFB-steering-wheel/
├── firmware/                   ESP32 端（MicroPython），这些文件要传到板子上
│   ├── pinconfig.py            ★ 唯一需要常改的配置：引脚、手感、按键名、踏板、灯
│   ├── main.py                 开机流程、采零点、主循环、PC 命令分发
│   ├── xiaomi_motor.py         CAN 驱动：命令码、参数表、错误位解析
│   ├── uart_link.py            帧构造/解析 + FRAME_API 版本
│   ├── cfg_store.py            wheel_cfg.txt 固化（白名单键）
│   ├── wheel_buttons.py        按键消抖/扫描 → 按键名
│   ├── pcf8575.py              I²C 扩展驱动 + 地址扫描
│   ├── foot_pedal.py           双路 ADC 只读原始值（不做标定）
│   ├── status_led.py           单色 / WS2812 状态灯
│   ├── memcheck.py             内存体检（遇到 MemoryError 先跑它）
│   ├── uart_selftest.py        UART2 回环/外发自检
│   ├── pedal_test.py           踏板 ADC 原始值诊断
│   └── tools.py                另一套 MIT 模式 CAN 控制器参考
├── host/                       Windows 端：配置界面 + 手柄映射器
│   ├── config_gui.py           ★ Tk 界面：样条曲线、力量曲线、26 个滑块、遥测、标定
│   ├── gamepad_mapper.py       串口 → Xbox 360 手柄，震动 → <V,...>，热重载
│   ├── serial_monitor.py       原始字节监听（专治"为什么没数据"）
│   ├── btn_map.txt             ★ PC 端唯一配置文件
│   ├── build_exe.py            PyInstaller 打包（--bump / --clean）
│   ├── launcher.py             ASCII 启动壳（绕开 .bat 的 GBK 坑）
│   ├── run_gui.bat             双击入口
│   ├── requirements.txt        上位机依赖
│   ├── force_curve.json        力量曲线（角度 → 电流）
│   └── steering_profile.json   完整配置快照
├── hardware/                   物料清单 + 接线图（CERN-OHL-W-2.0）
├── docs/                       协议、调参、标定、排障、架构设计
└── LICENSES/                   CERN-OHL-W-2.0 与 CC BY 4.0 原文
```

## 30 秒看懂串口协议

一条消息一行，`<…>\n`，115200 8N1。完整规范在 [`docs/protocol.md`](docs/protocol.md)。

**ESP32 → PC，50 Hz，11 个逗号分隔字段：**

```
<角度°,力矩A,实测电流A,转速°/s,油门,刹车,油门原始,刹车原始,K_SPRING,MAX_CURRENT,['RY','LB']>
```

`油门/刹车` 两字段固定 `0.0`（归一化在 PC 做）；`原始` 是 0–65535 的 ADC 值；最后两个是**当前
生效**的调参值，用于校验 `<CFG,…>` 到底有没有落地。

**PC → ESP32：**

| 帧 | 含义 |
|---|---|
| `<V,左,右>` | 震动，两个值 `0.0–1.0`，200 ms 收不到新帧自动停 |
| `<CFG,K_SPRING=0.02,MAX_CURRENT=4.0>` | 在线调参：立即生效**并**写进 `wheel_cfg.txt` |
| `<T,12.5>` | 直接指定目标角度（0 = 自动回中） |
| `<FCURVE,0:0,15.4:1.38,32.5:2.72,120:4.05>` | 力量曲线，≤12 个升序点；`<FCURVE,>` 清除 |
| `<SERVICE>` | 电机服务：清错误 → 使能 → 强制电流模式 → 重写限流 → 电流归零 |
| `<RESET>` | 删除 `wheel_cfg.txt`，下次上电回到 `pinconfig.py` 的值 |

解析器是防御式的：先丢弃第一个 `<` 之前的垃圾、单行上限 256 字节；`uart_link.FRAME_API` 版本对
不上时会直接拒绝启动 PC 通讯并打印人话，而不是抛一个看不懂的 `TypeError`。

## 调参速查表

从这组值出发，**一次只改一个**。数值对应参考硬件（电机直接连盘体）。

| 参数 | 默认 | 范围 | 作用 |
|---|---:|---|---|
| `MAX_CURRENT` | 3.0 A | 0.1–20 | 力矩硬上限，你的安全旋钮；要加弹簧就同时加它 |
| `K_SPRING` | 0.010 A/° | 0–0.30 | 刚度。偏 10° ≈ 0.10 A。0.03/0.05/0.08 配 4/5/8 A 是个好梯度 |
| `K_DAMPER` | 0.0010 A/(°/s) | 0–0.02 | 阻尼，压振荡。弹簧乘 N，阻尼乘 √N |
| `DEAD_ZONE_DEG` | 1.0° | 0–10 | 中心死区，消掉原地嗡嗡抖；**阻尼项在死区内仍然生效** |
| `K_INT` | 0.0 | 0–0.05 | 积分项，抵消恒定负载；没需求就关着 |
| `EMA_ALPHA` | 0.5 | 0.05–1.0 | 电流低通，越小越顺也越"肉" |
| `FRICTION_COMP` | 0.0 | 0–1 | 静摩擦补偿，让小误差也动起来，但容易在中心抖 |
| `MAX_WHEEL_SPEED_DPS` | 600 | 0–3000 | 超过这个转速额外加反向阻尼，保护盘体和手 |
| `DIR_SIGN` | +1 | ±1 | 你往左打它往左推，就改成 −1 |
| `VIB_FORCE` | 1.2 A | — | `kick` 模式震动幅度 |
| `VIB_GAIN` / `VIB_MAX` | 1.5 / 2.0 A | — | `offset` 模式（按比例震动） |

判断标准很简单：**松手后能回到中心、且不来回晃**。晃就加 `K_DAMPER` 或减 `K_SPRING`；发软就加
`K_SPRING` 和 `MAX_CURRENT`；中心嗡嗡响就加 `DEAD_ZONE_DEG` 或把 `FRICTION_COMP` 降到 0。

## 打包成独立 exe

```powershell
cd host
python -m pip install pyinstaller
python build_exe.py --bump --clean
# -> host/dist/XiaomiWheelConfig_vX.Y.Z.exe  单文件、无控制台，约 45 MB
```

分发时把 exe 和 `btn_map.txt` / `force_curve.json` 放一起（打包脚本会自动拷贝到 `dist/`），
再让用户装一次 ViGEmBus。

## 常见问题

| 现象 | 先查什么 |
|---|---|
| 启动就 `MemoryError` | 板上文件不对/有残留。看 `[内存]` 逐行打印，删掉残留的 `pedal_*.py`；用 **Ctrl-D**（不是 Ctrl-C）复位 |
| `OSError: [Errno 116] ETIMEDOUT` | CAN 读不到电机：没上电 / `CAN_H`-`CAN_L` 接反 / 缺 120 Ω / `MOTOR_ID` 不对 |
| 16 个按键全读 `1` | SCL/SDA 接反（不报错，只是扫不到）、没共地、扩展板没接 3V3 |
| 刹车一直 0 或 65535 | ADC 换通道后首次转换是废值，或信号线虚焊（这个坑真踩过） |
| 电脑收不到数据 | `0 字节` = 物理链路；有字但不是 `<…>` = 连到了 REPL 口；有 `<…>` = 链路没问题，去查上位机 |
| 遥测一直是 `-` | 口被 Thonny/上一个脚本占了，或者你根本没点【连接】 |
| 界面中文变方块 | 缺中文字体；程序启动会自动挑一个并在日志里打印字体名 |
| 双击 bat 一闪就退 | 历史 GBK/UTF-8 坑，用 `run_gui.bat`（刻意保持纯 ASCII） |
| 打死方向盘后突然没力 | 电机保护（反拖导致母线过压/过流）。按 `<SERVICE>` 复位，并检查电源 |

带根因分析的完整清单见 [`docs/troubleshooting.md`](docs/troubleshooting.md)。

## 已知限制与路线图

如实列出，不是假设：

- **只有一套参考硬件**：没有外壳图纸、没有 PCB，除上表外没有正式 BOM。你的电机减速比不同，
  参数必然要重调。
- **界面与日志只有中文**：GUI 标签、固件打印都是中文。英文界面的字符串表是一个好上手的贡献点。
- **还没有闭环的游戏力反馈**：目前游戏只能"震"方向盘（`<V,…>`）；`<T,度>` 帧已经留好接口，
  但没有随仓库发布的游戏侧实现。
- **ESP32 内存到顶了**：开机路径吃约 56 KB / 干净开机约 100 KB，新功能必须靠"逻辑搬到 PC"、
  模块冻结进固件、或 `mpy-cross` 预编译 `.mpy` 来腾地方。
- **力量曲线不固化在 ESP32**：上位机连上时重新下发。
- **16 个按键 → 14 个 XUSB 键**：必然有两组重复映射。
- **上位机只有 Windows**（依赖 ViGEmBus）；Linux 要用 `uinput`，还没开始做。

路线图：英文界面、每游戏 FFB 适配层（遥测 → `<T>`）、CAN 自动识别电机 ID、外壳定型后补
STEP + 完整接线图。

## 参与贡献

欢迎提 issue 和 PR，特别需要：

- `host/config_gui.py` 与固件日志的**英文界面**
- 你自己装车的照片（README 里想放一个 gallery）
- 其它电机型号的调参预设（请附电机型号和减速比）

动手前请读 [`CONTRIBUTING.md`](CONTRIBUTING.md)；改固件请先看
[`docs/architecture.md`](docs/architecture.md#the-memory-budget) 里的内存预算。安全问题请走
[`SECURITY.md`](SECURITY.md)。

## 许可证

仓库**三许可**并行，让每种作品都用合适的协议（逐条义务说明见 [`LICENSING.md`](LICENSING.md)）：

| 路径 | 内容 | 许可证 |
|---|---|---|
| `firmware/`、`host/` | 源代码 | **MIT** — [`LICENSE`](LICENSE) |
| `hardware/` | 接线图、BOM、机械图纸 | **CERN-OHL-W-2.0** — [`LICENSES/CERN-OHL-W-2.0.txt`](LICENSES/CERN-OHL-W-2.0.txt) |
| `docs/`、`README*`、`docs/images/` | 文档与原创插图 | **CC BY 4.0** — [`LICENSES/CC-BY-4.0.txt`](LICENSES/CC-BY-4.0.txt) |

第三方组件各自保留原许可，见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。一句话总结：
**代码可以随便用（MIT）**；**照着做硬件、改硬件就要按 CERN-OHL-W 把改动开源**；**文档和图片
转发请署名（CC BY）**。

## 致谢与第三方

- **MicroPython**（MIT）——运行时，以及 ESP32 端口的 CAN 支持（`machine.CAN` / `esp32.CAN`）。
- **vgamepad**（MIT）与 **ViGEmBus**（BSD-3-Clause，Nefarius）——让游戏看见一个普通 Xbox 手柄。
- **pyserial**（BSD-3）、**numpy**（BSD-3）、**matplotlib**（PSF 风格）、**keyboard**（MIT）。
- 电机的 **CAN 协议**沿用厂商 CyberGear / MIT 模式的公开文档。厂商 PDF **不在本仓库分发**
  （版权不是我们的），本固件用到的命令码在 [`docs/protocol.md`](docs/protocol.md) 里从零写清。
- 项目图标与 README 横幅是原创作品，由 `_build/make_assets.py` 绘制，按 MIT 发布
  （见 [`docs/images/`](docs/images)）。
- 感谢模拟赛车 DIY 社区，是那些公开的 FFB 项目让这套控制思路变得可上手。

## 安全须知

⚠️ **30 N·m 的关节电机能夹断手指，24 V 13 A 能把扳手焊在端子上。**

- 从 `MAX_CURRENT = 3 A`、`USE_MODE = 1` 开始，手感没稳定前**不要**接游戏。
- 电机通电时，手不要伸进盘体；用夹具或试验台固定。
- `MOTOR_CURRENT_LIMIT`（电机参数 20，默认 10 A）必须 ≥ `MAX_CURRENT`，这是你反拖打死时的
  第二道保险。
- 24 V 电源请带保险，并在电机供电线上串一个物理急停/开关。
- 这是没有认证的爱好者项目。搭建、通电、使用风险自负。

---

<p align="center">
  <a href="README.md">English README</a> ·
  <a href="docs/protocol.md">协议</a> ·
  <a href="docs/troubleshooting.md">排障</a> ·
  <a href="CONTRIBUTING.md">参与贡献</a>
</p>
