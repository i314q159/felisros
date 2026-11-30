import glob
import os
import re

try:
    import pwd
except ImportError:  # Windows 控制端没有 pwd，安装流程只在 Linux 目标机执行
    pwd = None

BLOCK_START = "# >>> felisros >>>"
BLOCK_END = "# <<< felisros <<<"
CMAKE_GLOB = "/opt/ros/*/share/rosidl_adapter/cmake/rosidl_adapt_interfaces.cmake"


def home_dir():
    user = os.environ.get("SUDO_USER")
    if user and user != "root":
        return os.path.expanduser("~" + user), user
    return os.path.expanduser("~"), None


def login_shell(user=None):
    """目标用户（缺省当前用户）的 login shell，例如 /bin/bash；查不到时返回空串。"""
    if pwd is None:
        return ""
    try:
        entry = pwd.getpwnam(user) if user else pwd.getpwuid(os.getuid())
    except (KeyError, OSError):
        return ""
    return entry.pw_shell or ""


def rc_path(home, user=None):
    """按目标用户的 login shell 选择 rc 文件：zsh 用 .zshrc，其余默认 .bashrc。

    sudo 下当前进程的 $SHELL 是 root 的 shell，不能用来判断目标用户；
    只有查不到目标用户时才退回 $SHELL。
    """
    shell = login_shell(user)
    if not shell and not user:
        shell = os.environ.get("SHELL", "")
    return os.path.join(home, ".zshrc" if shell.endswith("zsh") else ".bashrc")


def strip_block(text):
    pattern = re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END) + r"\n?"
    return re.sub(pattern, "", text, flags=re.S)


def setup_script(version, rc):
    """zsh 且该 ROS 版本自带 setup.zsh 时优先使用；ROS 1 只有 setup.bash。"""
    if rc.endswith(".zshrc"):
        zsh_setup = "/opt/ros/{}/setup.zsh".format(version)
        if os.path.exists(zsh_setup):
            return zsh_setup
    return "/opt/ros/{}/setup.bash".format(version)


def write_block(path, version):
    existing = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as handle:
            existing = handle.read()
    body = "{}\nsource {}\n{}\n".format(BLOCK_START, setup_script(version, path), BLOCK_END)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(strip_block(existing).rstrip("\n") + "\n\n" + body)


def fix_rosidl(runner, report=None):
    for path in glob.glob(CMAKE_GLOB):
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except OSError:
            continue
        if "idl_tuples ENCODING UTF-8)" in content:
            continue
        if 'idl_output}" idl_tuples)' not in content:
            continue
        cmd = "sed -i.felisros-bak 's#idl_output}}\" idl_tuples)#idl_output}}\" idl_tuples ENCODING UTF-8)#' " + path
        if runner.run(cmd, timeout=60, sudo=True).ok and report:
            report("已修复 {} 在中文路径下编译报错的问题".format(path.split("/")[3]), "ok")


def configure(runner, version, report=None):
    home, owner = home_dir()
    path = rc_path(home, owner)
    write_block(path, version)
    if owner:
        runner.run("chown {} {}".format(owner, path), sudo=True)
    runner.emit("已写入环境变量: " + path, "ok")
    if report:
        report("环境变量写入 {}，新开终端自动生效".format(path), "ok")
    fix_rosidl(runner, report)
