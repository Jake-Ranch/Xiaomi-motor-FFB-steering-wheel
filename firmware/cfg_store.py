# cfg_store.py — PC 下发参数的【固化文件】读写（wheel_cfg.txt）


def load_persisted(cfg_file, whitelist):
    # 开机读 cfg_file，返回 {参数名: float值}；注释行/坏行/白名单外的键一律忽略
    try:
        f = open(cfg_file, "r")
        lines = f.read().splitlines()
        f.close()
    except OSError:
        return {}
    out = {}
    for ln in lines:
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        k = k.strip()
        if k not in whitelist:
            continue
        try:
            out[k] = float(v.strip())
        except ValueError:
            continue
    return out


def save_persisted(cfg_file, whitelist, items):
    # 把 {参数名: 值字符串} 【合并】写进 cfg_file：旧键保留、新键覆盖、白名单外丢弃
    # （踏板标定分几次推，整文件覆盖会把上一批键冲掉，所以必须合并）
    old = {}
    try:
        f = open(cfg_file, "r")
        for ln in f.read().splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k = k.strip()
            if k not in whitelist:
                continue
            old[k] = v.strip()
        f.close()
    except OSError:
        pass                      # 文件还不存在 = 第一次固化
    old.update(items)
    try:
        f = open(cfg_file, "w")
        # 头部注释刻意用纯 ASCII：这个文件会被 PC/各种编辑器直接打开，中文会乱码
        f.write("# ESP32 persisted wheel params (auto-written when PC sends <CFG>)\n")
        f.write("# Priority: pinconfig.py < this file < live <CFG>\n")
        f.write("# To go back to pinconfig.py values: send <RESET> or delete this file\n")
        for k in sorted(old):
            f.write("%s=%s\n" % (k, old[k]))
        f.close()
        return True
    except OSError as e:
        print("[配置] 固化失败（没写进 %s）: %s" % (cfg_file, e))
        return False


def clear_persisted(cfg_file):
    # <RESET> 命令：删掉固化文件。运行值不动，重启后回到 pinconfig.py
    try:
        import os
        os.remove(cfg_file)
        print("[PC] 已删除固化文件 %s —— 重启后回到 pinconfig.py 的值" % cfg_file)
    except OSError:
        print("[PC] 没有固化文件 %s（本来就是干净的，不用清）" % cfg_file)
