"""
打包脚本 — 把 config_gui.py 打成单文件 exe
=====================================================================
用法：
    python build_exe.py                  # 用当前版本号打包
    python build_exe.py --bump           # 版本号 +1 再打包
    python build_exe.py --clean          # 先清理 build/ dist/ 再打包
    python build_exe.py --bump --clean   # 两个都做

输出：
    dist/XiaomiWheelConfig_vX.Y.Z.exe
    dist/btn_map.txt        （和 exe 放一起，可编辑）
    dist/spline_curve.json  （可选，没有的话程序会用默认线性曲线）

分发给别人时给这三样即可（外加 ViGEmBus 驱动，装一次）：
    1. XiaomiWheelConfig_vX.Y.Z.exe
    2. btn_map.txt
    3. ViGEmBus: https://github.com/nefarius/ViGEmBus/releases
"""

import fnmatch
import os
import shutil
import subprocess
import sys
from datetime import datetime

# GBK 控制台下打印 ❌/✅ 会 UnicodeEncodeError；matplotlib 的深层导入链会撞递归上限
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.setrecursionlimit(5000)

HERE = os.path.dirname(os.path.abspath(__file__))
GUI_SCRIPT = os.path.join(HERE, "config_gui.py")
MAPPER = os.path.join(HERE, "gamepad_mapper.py")
BTN_MAP = os.path.join(HERE, "btn_map.txt")
SPLINE = os.path.join(HERE, "spline_curve.json")
FORCE_CURVE = os.path.join(HERE, "force_curve.json")
ICON = os.path.join(HERE, "steering-wheel.ico")
if not os.path.exists(ICON):                      # 原创图标默认放在 assets/ 里
    ICON = os.path.join(HERE, "assets", "steering-wheel.ico")
VERSION_FILE = os.path.join(HERE, "VERSION")
EXE_BASENAME = "XiaomiWheelConfig"


def read_version():
    if not os.path.exists(VERSION_FILE):
        return (1, 0, 0)
    try:
        parts = open(VERSION_FILE).read().strip().split(".")
        return (int(parts[0]), int(parts[1]), int(parts[2]))
    except Exception:
        return (1, 0, 0)


def write_version(ver):
    with open(VERSION_FILE, "w") as f:
        f.write("%d.%d.%d\n" % ver)


def main():
    if not os.path.exists(GUI_SCRIPT):
        print("❌ 找不到 %s" % GUI_SCRIPT)
        sys.exit(1)
    if not os.path.exists(MAPPER):
        print("❌ 找不到 %s（GUI 要靠它做手柄映射）" % MAPPER)
        sys.exit(1)

    ver = read_version()
    if "--bump" in sys.argv:
        ver = (ver[0], ver[1], ver[2] + 1)
        write_version(ver)
    ver_str = "v%d.%d.%d" % ver
    exe_name = "%s_%s" % (EXE_BASENAME, ver_str)

    if "--clean" in sys.argv:
        for d in ("build", "dist"):
            p = os.path.join(HERE, d)
            if os.path.exists(p):
                shutil.rmtree(p)
                print("  已清理 %s/" % d)
        for f in os.listdir(HERE):
            if fnmatch.fnmatch(f, "*.spec"):
                os.remove(os.path.join(HERE, f))
                print("  已删除 %s" % f)

    sep = os.pathsep
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--name", exe_name,
        "--noconfirm",
        # GUI 用到 tkinter + matplotlib，隐藏控制台窗口
        "--windowed",
        # ★ 关键：把手柄脚本和默认配置一起打进去
        #   （GUI 按【文件路径】加载 gamepad_mapper.py，所以必须作为数据文件带上）
        "--add-data", "%s%s." % (MAPPER, sep),
        "--add-data", "%s%s." % (BTN_MAP, sep),
        "--hidden-import", "vgamepad",
        "--hidden-import", "keyboard",
        "--hidden-import", "serial",
        "--hidden-import", "serial.tools.list_ports",
        "--hidden-import", "matplotlib.backends.backend_tkagg",
        "--collect-all", "matplotlib",
        "--collect-all", "vgamepad",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PySide2",
        "--exclude-module", "PySide6",
        "--exclude-module", "IPython",
        "--exclude-module", "pytest",
        # 本机若装了 torch 等大型库，PyInstaller 走它们依赖树会递归爆栈
        "--exclude-module", "torch",
        "--exclude-module", "torchvision",
        "--exclude-module", "tensorflow",
        "--exclude-module", "jax",
        "--exclude-module", "pandas",
        "--exclude-module", "scipy",
        "--exclude-module", "sklearn",
    ]
    if os.path.exists(SPLINE):
        cmd += ["--add-data", "%s%s." % (SPLINE, sep)]
    if os.path.exists(FORCE_CURVE):
        cmd += ["--add-data", "%s%s." % (FORCE_CURVE, sep)]
    if os.path.exists(ICON):
        cmd += ["--icon", ICON]
    # 图标也打进包里，这样 GUI 运行时也能给窗口设图标（assets 里还有一份备份）
    if os.path.exists(ICON):
        cmd += ["--add-data", "%s%s." % (ICON, sep)]

    cmd.append(GUI_SCRIPT)

    print("=" * 62)
    print("  打包 %s.exe   (版本 %s)" % (exe_name, ver_str))
    print("  时间: %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 62)
    rc = subprocess.run(cmd, cwd=HERE).returncode

    if rc != 0:
        print("\n❌ 打包失败（返回码 %d）" % rc)
        print("   常见原因：没装 PyInstaller ->  python -m pip install pyinstaller")
        sys.exit(1)

    exe = os.path.join(HERE, "dist", exe_name + ".exe")
    size_mb = os.path.getsize(exe) / 1024.0 / 1024.0 if os.path.exists(exe) else 0
    # 配置文件要放在 exe 旁边（exe 内的是只读的，改不了）
    for src in (BTN_MAP, SPLINE, FORCE_CURVE):
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(HERE, "dist", os.path.basename(src)))

    print()
    print("=" * 62)
    print("  ✅ 打包成功: %s.exe  (%.1f MB)" % (exe_name, size_mb))
    print("  输出目录: %s" % os.path.join(HERE, "dist"))
    print()
    print("  分发清单：")
    print("    1. %s.exe" % exe_name)
    print("    2. btn_map.txt        （放 exe 旁边，可编辑）")
    print("    3. spline_curve.json  （可选）")
    print("    4. ViGEmBus 驱动（装一次）")
    print("       https://github.com/nefarius/ViGEmBus/releases")
    print("=" * 62)


if __name__ == "__main__":
    main()
