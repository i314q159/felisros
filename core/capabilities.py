import os

def is_linux():
    return (
        os.name == "posix"
        and hasattr(os, "uname")
        and os.uname().sysname == "Linux"
    )


WINDOWS = os.name == "nt"
LINUX = is_linux()
ROLE = "full" if LINUX else "control"

CAPABILITIES = {
    "local_install": LINUX,
    "local_update": LINUX,
    "remote_install": True,
    "remote_update": True,
    "distribute": True,
    "generate_config": True,
    "self_update": LINUX,
}

DENY_MESSAGES = {
    "local_install": "非 Linux 端是控制端，不允许在本机安装 ROS；请通过局域网批量部署到 Linux 设备",
    "local_update": "非 Linux 端是控制端，不安装也不更新自身；可以给 Linux 设备分发更新",
    "self_update": "非 Linux 端是控制端，不安装也不更新自身；可以给 Linux 设备分发更新",
}


def manifest():
    return {
        "role": ROLE,
        "platform": platform_name(),
        "capabilities": dict(CAPABILITIES),
        "description": "控制端：只管理 Linux 设备，不在非 Linux 本机安装或更新"
        if not LINUX
        else "完整端：本机安装、设备互更新、批量部署全部可用",
    }


def platform_name():
    if WINDOWS:
        return "Windows"
    if os.name == "posix" and hasattr(os, "uname"):
        return "Linux" if os.uname().sysname == "Linux" else os.uname().sysname
    return os.name


def allow(action):
    if CAPABILITIES.get(action, False):
        return True
    raise PermissionError(DENY_MESSAGES.get(action, "当前平台不支持此操作: " + str(action)))


def is_windows():
    return WINDOWS
