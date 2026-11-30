import glob
import os
import platform
import shutil
import subprocess

ARCH_TABLE = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "armv8l": "arm64",
    "armv7l": "armhf",
    "armv6l": "armhf",
    "i686": "i386",
    "i386": "i386",
}

CONTROL_PROFILE = {
    "distro": "ubuntu",
    "version": "24.04",
    "codename": "noble",
}

ROOT_INSTALL_DENIED = "felisros 禁止以 root 身份安装 ROS，请改用普通用户运行并填写该用户的 sudo 密码"


def parse_key_values(path):
    data = {}
    if not os.path.exists(path):
        return data
    with open(path, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def normalize_arch(machine):
    return ARCH_TABLE.get(machine.lower(), machine.lower())


def installed_ros():
    return sorted(path.split("/")[3] for path in glob.glob("/opt/ros/*/setup.bash"))


def is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def sudo_state():
    """本机 sudo 现状，以及是否允许在本机安装 ROS。"""
    if is_root():
        # 以 root 运行会把 shell 环境写进 root 的 home，也失去了 sudo 权限边界，
        # 因此安装器统一禁止 root；这里同步告知界面，避免用户点下必然失败的安装。
        return {
            "root": True,
            "available": True,
            "passwordless": True,
            "install_allowed": False,
            "reason": ROOT_INSTALL_DENIED,
        }
    if not shutil.which("sudo"):
        return {
            "root": False,
            "available": False,
            "passwordless": False,
            "install_allowed": False,
            "reason": "系统里没有 sudo 命令, 无法安装 ROS, 请安装 sudo 后用普通用户运行 felisros",
        }
    try:
        probe = subprocess.run(
            ["sudo", "-n", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        passwordless = probe.returncode == 0
    except (OSError, subprocess.SubprocessError):
        passwordless = False
    return {
        "root": False,
        "available": True,
        "passwordless": passwordless,
        "install_allowed": True,
        "reason": "",
    }


def free_space_gb(path="/"):
    try:
        return round(shutil.disk_usage(path).free / 1024 ** 3, 1)
    except OSError:
        return None


class SystemInfo:
    def __init__(self):
        self.control_host = platform.system() != "Linux"
        if self.control_host:
            self.distro = CONTROL_PROFILE["distro"]
            self.pretty = "{} 控制端（局域网部署）".format(platform.system())
            self.version = CONTROL_PROFILE["version"]
            self.codename = CONTROL_PROFILE["codename"]
            self.arch = normalize_arch(platform.machine())
            self.kernel = ""
            self.free_gb = None
            self.ros_versions = []
            return

        release = parse_key_values("/etc/os-release")
        self.distro = (release.get("ID") or "").lower()
        self.pretty = release.get("PRETTY_NAME") or self.distro
        self.version = release.get("VERSION_ID") or ""
        self.codename = (
            release.get("VERSION_CODENAME")
            or release.get("UBUNTU_CODENAME")
            or release.get("DEBIAN_CODENAME")
            or parse_key_values("/etc/lsb-release").get("DISTRIB_CODENAME")
            or ""
        )
        self.arch = normalize_arch(platform.machine())
        self.kernel = platform.release()
        self.free_gb = free_space_gb()
        self.ros_versions = installed_ros()

    def to_dict(self):
        return {
            "control_host": self.control_host,
            "distro": self.distro,
            "pretty": self.pretty,
            "version": self.version,
            "codename": self.codename,
            "arch": self.arch,
            "kernel": self.kernel,
            "free_gb": self.free_gb,
            "ros_versions": self.ros_versions,
        }
