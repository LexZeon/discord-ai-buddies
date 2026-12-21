"""Single entry point. Only the project-local virtual environment is modified."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app"
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
LOCK = ROOT / "requirements.txt"
STAMP = ENV / ".buddies-installed"
FLAGS = ["-I", "-B", "-X", "utf8"]


def tool(command):
    # Installation tools do not need Discord or model credentials.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("BUDDIES_", "DISCORD_", "DEEPSEEK_"))
           and not k.upper().endswith(("_BOT_TOKEN", "_API_KEY"))}
    return subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def install():
    if not PYTHON.exists():
        print("Creating .venv…  /  创建项目虚拟环境…", flush=True)
        if not tool([sys.executable, *FLAGS, "-m", "venv", str(ENV)]):
            print("Install Python 3.11+ with venv and pip. / 请安装带 venv 和 pip 的 Python 3.11 或更新版。")
            return False
    stamp = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    check = [str(PYTHON), *FLAGS, "-c",
             "import sys, discord, aiohttp, tzdata; assert sys.version_info >= (3,11); "
             "sys.platform == 'win32' or __import__('cryptography.fernet')"]
    if STAMP.exists() and STAMP.read_text(encoding="ascii") == stamp and tool(check):
        return True
    print("Installing pinned dependencies…  /  安装已锁定的依赖…", flush=True)
    if not tool([str(PYTHON), *FLAGS, "-m", "pip", "--disable-pip-version-check", "--no-input",
                 "install", "--only-binary=:all:", "--require-hashes", "-r", str(LOCK)]):
        print("Install failed. Check PyPI access, pip and available wheels. Try CPython 3.13.")
        print("安装失败，请检查 PyPI 网络连接、pip 和平台支持。建议使用 CPython 3.13。")
        return False
    if not tool(check):
        print("The virtual environment failed its import check. / 虚拟环境导入检查未通过。")
        return False
    STAMP.write_text(stamp, encoding="ascii")
    return True


def main(argv):
    if sys.version_info < (3, 11):
        print("Python 3.11+ required. / 需要 Python 3.11 或以上版本。")
        return 2
    # Management commands remain usable without PyPI or a working virtual environment.
    plain = any(a in ("--help", "-h", "--stop", "--status") for a in argv)
    if not plain and not install():
        return 2
    python = sys.executable if plain else str(PYTHON)
    command = [python, *FLAGS, str(APP / "cli.py"), *argv]
    if os.name == "posix":
        os.execv(python, command)  # SIGTERM reaches the actual process in foreground mode.
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        raise SystemExit(130)
    except OSError:
        print("Cannot use the project directory. / 请检查项目目录和文件权限。")
        raise SystemExit(2)
