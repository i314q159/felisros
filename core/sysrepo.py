from . import mirrors


def rank(system, report=None):
    ranked = mirrors.rank(system)
    for item in ranked:
        if report:
            if item["status"] == "ok":
                report("{}\t{}\t{} KB/s".format(item["label"], item["url"], item["speed"]), "out")
            elif item["status"] == "missing":
                report("{}\t镜像里没有 {} 版本".format(item["label"], system.codename), "info")
            else:
                report("{}\t连接失败".format(item["label"]), "info")
    return ranked


def switch(runner, apt, system, report=None, excluded=None):
    """测速并切换系统源。

    返回 {"source", "preserved", "reason"}：
    - source 为选中的镜像（失败时为 None）；
    - preserved 表示原系统源是否保持原样（未被修改或已成功回滚）。
    全部候选源都失败时会恢复切换前的配置，不再让 sources.list 停在
    最后一个不可用的镜像上。
    """
    excluded = excluded or set()
    ranked = rank(system, report)
    usable = [item for item in ranked if item["status"] == "ok" and item["name"] not in excluded]
    if not usable and not mirrors.is_debian(system):
        if report:
            report("{} 已停止官方支持, 改用旧版本归档源".format(system.codename), "warn")
        ranked = mirrors.rank(system, mirrors.UBUNTU_OLD_MIRRORS)
        usable = [item for item in ranked if item["status"] == "ok"]
    if not usable:
        if report:
            report("没有找到可用的系统镜像源", "err")
        return {"source": None, "preserved": True, "reason": "没有找到可用的系统镜像源"}
    state = None
    for item in usable:
        if state is None:
            state = mirrors.snapshot(runner, system)
            if state is None:
                if report:
                    report("无法备份当前系统软件源, 为安全起见放弃切换", "err")
                return {
                    "source": None,
                    "preserved": True,
                    "reason": "无法备份当前系统软件源",
                }
        if report:
            report("尝试系统源: {} {}".format(item["label"], item["url"]), "info")
        if not mirrors.write(runner, system, item["url"]):
            continue
        if apt.update().ok:
            mirrors.discard(runner, state)
            if report:
                report("系统软件源已切换: " + item["label"], "ok")
            return {"source": item, "preserved": True, "reason": ""}
        if report:
            report("apt update 未通过, 换下一个系统源", "warn")
    if state and mirrors.restore(runner, state):
        if report:
            report("所有候选系统源都不可用, 已恢复原来的系统软件源", "warn")
        return {
            "source": None,
            "preserved": True,
            "reason": "系统源切换失败, 已恢复原配置",
        }
    if report:
        report(
            "所有候选系统源都不可用, 且无法恢复原系统软件源, 请手动检查 {} 和备份文件".format(
                state["target"] if state else "系统软件源"
            ),
            "err",
        )
    return {
        "source": None,
        "preserved": False,
        "reason": "系统源切换失败且无法恢复原配置",
    }
