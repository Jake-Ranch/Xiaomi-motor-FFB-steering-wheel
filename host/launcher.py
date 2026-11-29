"""无中文名的启动壳：bat 文件会被 cmd 按 ANSI/GBK 解析，写不了 UTF-8 中文路径，
所以用这个 ASCII 名字的壳把执行转给中文名的 GUI 脚本。"""
import os
import runpy

_HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(_HERE)
runpy.run_path(os.path.join(_HERE, "config_gui.py"), run_name="__main__")
