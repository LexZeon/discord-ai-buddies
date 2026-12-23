"""Install, update and look after the buddies on a Windows PC that keeps them online.

deploy.py --server ACTION [--host NAME] runs this. Without --host the server is this PC, from an administrator
terminal. With --host it is another PC that this one reaches with `ssh NAME`, with an administrator account.

On the server the program and its own Python are in C:\\Program Files\\DiscordAIBuddies\\<time>. The data is in the
folder of LOCAL SERVICE, a Windows account with few rights. A start-up task starts it with Windows, before anybody
signs in, and looks every minute whether it still runs. No network port is opened.

Credentials and profiles only travel through standard input and are encrypted again before they reach the disk.
One set of tokens must never be online twice, so this computer keeps a note while the buddies are away.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import zipfile

import cli
import hosted
import runtime
import settings

ACTIONS = ("install", "update", "status", "stop", "start", "remove")
AWAY = "on-server"  # The note. It holds the ssh name, or nothing when the server is this PC.
KEEP = 3  # Versions on the server.
OFF = 120  # Seconds an update may hold the old version. After that it comes back, even if the connection dropped.
LOCAL_ONLY = {"config.secret", "status.json", "runtime.lock", "stop.request", "storage.key", AWAY,
              hosted.HOLD, hosted.REPORT, hosted.LOG, hosted.MODEL, "config.old"}
NOT_NEEDED = {"test", "idlelib", "ensurepip", "lib2to3", "tkinter", "turtledemo", "site-packages", "__pycache__", "pip"}

BOOTSTRAP = r"""
$stdin=New-Object IO.StreamReader ([Console]::OpenStandardInput()), ([Text.Encoding]::ASCII)
& ([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($stdin.ReadLine()))))
"""

HEAD = r"""
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding $false
$app="$env:ProgramFiles\DiscordAIBuddies"
$data="$env:SystemRoot\ServiceProfiles\LocalService\AppData\Local\DiscordAIBuddies"
$task='Discord AI Buddies Server'
function Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()/1000 }
function Read-Json($file) { try { [IO.File]::ReadAllText("$data\$file") | ConvertFrom-Json } catch { $null } }
function Get-Copy { @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.ExecutablePath -like "$app\*" }) }
function Set-Hold($text) { New-Item -ItemType Directory -Force $data | Out-Null; [IO.File]::WriteAllText("$data\hold", $text) }
function New-Buddy($dir, $more) { New-ScheduledTaskAction -Execute "$dir\python\python.exe" -Argument "-I -B -X utf8 app\hosted.py$more" -WorkingDirectory $dir }
function Get-Account { New-ScheduledTaskPrincipal -UserId 'NT AUTHORITY\LOCAL SERVICE' -LogonType ServiceAccount -RunLevel Limited }
function Set-BuddyTask($dir) {
  $boot=New-ScheduledTaskTrigger -AtStartup
  $often=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
  $s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5
  Register-ScheduledTask -TaskName $task -Action (New-Buddy $dir '') -Trigger $boot,$often -Settings $s -Principal (Get-Account) -Force | Out-Null
}
function Get-Installed { $t=Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue; if ($t) { $t.Actions[0].WorkingDirectory } else { '' } }
function Stop-Buddies($text) {
  Set-Hold $text
  for ($i=0; $i -lt 100 -and @(Get-Copy).Count; $i++) { Start-Sleep -Milliseconds 200 }
  if (@(Get-Copy).Count) { Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue; Get-Copy | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep 1 }
  if (@(Get-Copy).Count) { throw 'the old copy does not stop' }
}
function Start-Buddies {
  # The task starts a copy every minute that leaves at once while the buddies are held. Let it leave first.
  for ($i=0; $i -lt 50 -and @(Get-Copy).Count; $i++) { Start-Sleep -Milliseconds 200 }
  if (Test-Path "$data\hold") { Remove-Item "$data\hold" -Force }
  Start-ScheduledTask -TaskName $task
}
function Get-Online($s) { if ($s -and $s.model -eq 'ready' -and -not $s.stopped -and ((Now)-$s.updated) -lt 30) { @($s.bots.PSObject.Properties | Where-Object { $_.Value.state -in 'online','limited' }).Count } else { 0 } }
function Wait-Online($old, $need, $seconds) {
  $end=(Now)+$seconds; $first=0
  while ((Now) -lt $end) {
    $s=Read-Json 'status.json'
    if ($s -and $s.session -ne $old -and (Get-Online $s) -ge $need) { if (-not $first) { $first=Now }; if ((Now)-$first -ge 15) { return $first } } else { $first=0 }
    Start-Sleep -Milliseconds 300
  }
  return 0
}
function Out($o) { [Console]::Out.WriteLine('RESULT ' + ($o | ConvertTo-Json -Compress -Depth 6)) }
"""

LOOK = r"""
$me=[Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
$sleep=@(powercfg /q SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | Where-Object { $_ -match '0x[0-9a-f]{8}\s*$' } | Select-Object -Last 2)
Out @{ admin=$me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator); machine=$env:PROCESSOR_ARCHITECTURE; installed=(Get-Installed); sleeps=[bool]($sleep.Count -eq 2 -and $sleep[0] -notmatch '0x0{8}\s*$') }
"""

RECEIVE = r"""
Add-Type -AssemblyName System.Security
New-Item -ItemType Directory -Force $data | Out-Null
$files=$stdin.ReadToEnd() | ConvertFrom-Json
foreach ($f in $files) {
  $bytes=[Convert]::FromBase64String($f.data)
  if ($f.secret) { $bytes=[Security.Cryptography.ProtectedData]::Protect($bytes, $null, 'LocalMachine') }
  $path=Join-Path $data $f.path
  New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
  if ($f.path -eq 'config.secret' -and (Test-Path $path)) { Copy-Item -Force $path "$data\config.old" }
  [IO.File]::WriteAllBytes("$path.new", $bytes)
  Move-Item -Force "$path.new" $path
}
Out @{ files=@($files).Count }
"""

# Tries the new version with the account that will run it. It does not go online.
UNPACK = r"""
$zip="$env:USERPROFILE\$stamp.zip"; $dir="$app\$stamp"
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $sum) { Remove-Item $zip -Force; throw 'the copy is damaged' }
New-Item -ItemType Directory -Force $dir | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($zip, $dir); Remove-Item $zip -Force
$report="$data\hosted-check.json"; if (Test-Path $report) { Remove-Item $report -Force }
$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 5
Register-ScheduledTask -TaskName "$task check" -Action (New-Buddy $dir ' --check') -Principal (Get-Account) -Settings $s -Force | Out-Null
try {
  Start-ScheduledTask -TaskName "$task check"
  for ($i=0; $i -lt 180 -and -not (Test-Path $report); $i++) { Start-Sleep -Milliseconds 500 }
} finally { Unregister-ScheduledTask -TaskName "$task check" -Confirm:$false }
$r=Read-Json 'hosted-check.json'
if (-not $r.ok) { Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue }
Out @{ dir=$dir; report=$r }
"""

SWITCH = r"""
$was=Get-Installed; $down=Now; $s=Read-Json 'status.json'
if ($was) { $n=Get-Online $s; if ($n) { $need=$n } }
try {
  Stop-Buddies ([string]([math]::Floor((Now)+$off)))
  $old=(Read-Json 'status.json').session; Set-BuddyTask $dir; Start-Buddies
  $up=Wait-Online $old $need 100
} catch { $up=0; $why="$_" }
if ($up) {
  if (Test-Path "$data\config.old") { Remove-Item "$data\config.old" -Force }
  Get-ChildItem $app -Directory | Sort-Object Name -Descending | Select-Object -Skip $keep | Where-Object { $_.FullName -notin $dir,$was } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
  Out @{ up=$true; gap=[math]::Round($up-$down) }
} else {
  $last=Read-Json 'status.json'; $back=0
  try {
    if ($was -and $was -ne $dir) {
      Stop-Buddies ([string]([math]::Floor((Now)+$off)))
      if (Test-Path "$data\config.old") { Move-Item -Force "$data\config.old" "$data\config.secret" }
      $old=(Read-Json 'status.json').session; Set-BuddyTask $was; Start-Buddies; $back=Wait-Online $old $need 100
    } else { Stop-Buddies ''; Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue }
  } catch { $why="$why / $_" }
  Out @{ up=$false; back=[bool]$back; why=$why; last=$last }
}
"""

STATUS = r"""
$s=Read-Json 'status.json'
$log=try { @([IO.File]::ReadAllLines("$data\run-log.txt", [Text.Encoding]::UTF8) | Select-Object -Last 5 | ForEach-Object { "$_" }) } catch { @() }
Out @{ installed=[bool](Get-Installed); running=[bool]@(Get-Copy).Count; held=(Test-Path "$data\hold"); age=$(if ($s) { (Now)-$s.updated } else { -1 }); status=$s; log=@($log)
  boot=(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('yyyy-MM-dd HH:mm') }
"""

HALT = "Stop-Buddies ''; Out @{ ok=$true }"

START = r"""
$old=(Read-Json 'status.json').session; Start-Buddies
Out @{ up=[bool](Wait-Online $old 1 100) }
"""

FETCH = r"""
Add-Type -AssemblyName System.Security
$list=Get-ChildItem $data -Recurse -File | ForEach-Object {
  $path=$_.FullName.Substring($data.Length+1).Replace('\','/'); $bytes=[IO.File]::ReadAllBytes($_.FullName)
  $secret=$path -eq 'config.secret' -or $path -like '*/profiles/*.dat'
  if ($secret) { $bytes=[Security.Cryptography.ProtectedData]::Unprotect($bytes, $null, 'LocalMachine') }
  @{ path=$path; secret=$secret; data=[Convert]::ToBase64String($bytes) }
}
Out @{ files=@($list) }
"""

CLEAN = r"""
Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
foreach ($folder in $data,$app) { if (Test-Path $folder) { Remove-Item $folder -Recurse -Force } }
Out @{ ok=$true }
"""


class Failed(Exception):
    """A step did not work. The text is safe to show."""


def quote(value):
    return str(value) if isinstance(value, int) else "'" + str(value).replace("'", "''") + "'"


class Server:
    """Runs PowerShell on the server. Replaced in the tests."""

    def __init__(self, host=""):
        if host and not re.fullmatch(r"[\w.@][\w.@-]*", host):
            raise Failed("Use the short name that works with ssh.")
        self.host = host
        self.options = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=5"]

    def run(self, script, send=b"", timeout=400, **values):
        """Run a script and return what it reports. A script never contains a secret. Those only follow it on stdin."""
        given = "".join(f"${name}={quote(value)}\n" for name, value in values.items())
        body = base64.b64encode((HEAD + given + script).encode()) + b"\n" + send
        # A Windows command line ends at 8191 characters, so it only holds a short start.
        start = base64.b64encode(BOOTSTRAP.encode("utf-16-le")).decode()
        command = f"powershell -NoProfile -NonInteractive -OutputFormat Text -EncodedCommand {start}"
        command = ["ssh", *self.options, self.host, command] if self.host else command.split()
        try:
            done = subprocess.run(command, input=body, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Failed("The server took too long to answer.") from None
        rows = [row for row in done.stdout.decode("utf-8", "replace").splitlines() if row.startswith("RESULT ")]
        if done.returncode or not rows:
            raise Failed(done.stderr.decode("utf-8", "replace").strip()[:600] or "No answer from the server.")
        return json.loads(rows[-1][7:])

    def upload(self, file):
        if not self.host:
            shutil.copy(file, Path.home() / file.name)
            return
        done = subprocess.run(["scp", *self.options, "-q", str(file), f"{self.host}:{file.name}"], capture_output=True)
        if done.returncode:
            raise Failed(done.stderr.decode("utf-8", "replace").strip()[:300])


# The copy that goes to the server.

def python_home():
    """The real folder of the Python in use. A copy of it works in any other folder."""
    home = Path(sys.base_prefix).resolve()
    if "WindowsApps" in home.parts or not (home / "python.exe").is_file():
        raise Failed("The Microsoft Store version of Python cannot be copied. Install Python from python.org or with uv.")
    return home


def bundle(folder):
    """The program with its own Python, so the server needs nothing installed."""
    home, python = python_home(), folder / "python"
    python.mkdir(parents=True)
    for file in home.iterdir():
        if file.name == "python.exe" or file.suffix.lower() == ".dll" or file.name.startswith("LICENSE"):
            shutil.copy2(file, python)
    shutil.copytree(home / "DLLs", python / "DLLs", ignore=shutil.ignore_patterns("tcl*", "tk*", "_tkinter*", "_test*", "*.pdb"))
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(home / "Lib", python / "Lib", ignore=lambda at, names: NOT_NEEDED & set(names) if Path(at) == home / "Lib" else skip(at, names))
    shutil.copytree(Path(sys.prefix) / "Lib" / "site-packages", python / "Lib" / "site-packages",
                    ignore=shutil.ignore_patterns("__pycache__", "pip", "pip-*"))
    root = settings.ASSETS.parent
    (folder / "app").mkdir()
    for file in (root / "app").glob("*.py"):
        shutil.copy2(file, folder / "app")
    shutil.copytree(root / "assets", folder / "assets")
    shutil.copy2(root / "LICENSE", folder)
    # Compile it here. The account on the server cannot write into the program folder.
    subprocess.run([str(python / "python.exe"), "-I", "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash",
                    str(folder / "app"), str(python / "Lib")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def pack(folder, target):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bag:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                bag.write(file, file.relative_to(folder).as_posix())
    return hashlib.sha256(target.read_bytes()).hexdigest()


def belongings(data, *, config_only=False):
    """What has to go to the server. Secrets are opened here, only in memory, and encrypted again over there."""
    def item(path, content, secret=False):
        return {"path": path, "secret": secret, "data": base64.b64encode(content).decode()}
    items = [item("config.secret", json.dumps({k: v for k, v in data.items() if v}).encode(), True)]
    if os.environ.get("DEEPSEEK_MODEL"):
        items.append(item(hosted.MODEL, os.environ["DEEPSEEK_MODEL"].encode("ascii")))
    home = settings.BASE / data["GUILD_ID"]
    for file in () if config_only else sorted(home.rglob("*")):
        if file.is_file():
            secret = file.parent.name == "profiles" and file.suffix == ".dat"
            content = file.read_bytes()
            items.append(item(file.relative_to(settings.BASE).as_posix(), settings.protect(content, True) if secret else content, secret))
    return items


def send(server, items):
    if server.run(RECEIVE, json.dumps(items).encode("ascii"))["files"] != len(items):
        raise Failed("Some files did not arrive.")


# This computer.

def away():
    """The ssh name of the server the buddies moved to, "" for a server on this PC, or None while they live here."""
    try:
        return (settings.BASE / AWAY).read_text("ascii").strip()
    except OSError:
        return None


def look(server, t):
    found = server.run(LOOK, timeout=60)
    if not found["admin"]:
        raise Failed(t("Use an administrator terminal, or an ssh account with administrator rights.",
                       "请用管理员终端运行。如果是另一台电脑，ssh 账号要有管理员权限。"))
    if found["machine"] == "AMD64" and sysconfig.get_platform() == "win-arm64":
        raise Failed(t("The server has an x64 processor and this project uses Python for ARM. Delete the .venv folder, then run "
                       "the same command with an x64 Python. With uv: uv run --no-project --python cpython-3.13-windows-x86_64-none python deploy.py …",
                       "服务器是 x64 处理器，而这个项目现在用的是 ARM 版 Python。请删除 .venv 文件夹，再用 x64 版 Python 运行同一条命令。"
                       "有 uv 的话：uv run --no-project --python cpython-3.13-windows-x86_64-none python deploy.py …"))
    return found


def deliver(server, items, t):
    """Test, send and try the new version while the running one stays online. Returns its folder on the server."""
    print(t("Running the offline tests…", "正在运行离线测试…"), flush=True)
    if cli.verify():
        raise Failed(t("The offline tests failed. Nothing was changed.", "离线测试没有通过，什么都没改。"))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(prefix="ai-buddies-", ignore_cleanup_errors=True) as tmp:
        print(t("Packing the program with its own Python…", "正在打包程序和它自己的 Python…"), flush=True)
        bundle(Path(tmp) / "files")
        file = Path(tmp) / f"{stamp}.zip"
        total = pack(Path(tmp) / "files", file)
        print(t(f"Sending {file.stat().st_size >> 20} MB…", f"正在发送 {file.stat().st_size >> 20} MB…"), flush=True)
        server.upload(file)
    if items:
        send(server, items)
    print(t("Trying it on the server without going online…", "正在服务器上试跑，不上线…"), flush=True)
    result = server.run(UNPACK, stamp=stamp, sum=total)
    report = result["report"] or {}
    if not report.get("ok"):
        raise Failed(t("The trial run failed. Nothing was switched.", "试跑没有通过，没有切换。") + " " + json.dumps(report))
    return result["dir"]


def switch(server, folder, need, t):
    result = server.run(SWITCH, dir=folder, need=need, off=OFF, keep=KEEP)
    if not result["up"]:
        print(t("The new version did not get every account online in time.", "新版没能让所有账号按时上线。"), result.get("why") or "")
        if result.get("last"):
            print(runtime.describe(result["last"], t))
    return result


def clean(server, t):
    """After an installation that failed, no credentials stay behind."""
    try:
        server.run(CLEAN, timeout=60)
    except Failed:
        print(t("Some files could not be deleted on the server. Try --server install again, or delete them there.",
                "服务器上有些文件没能删掉。请再试一次 --server install，或在那台上手动删除。"))


def install(server, t, data):
    if away() is not None:
        raise Failed(t("The buddies already run on a server. Use --server update.", "伙伴们已经在服务器上了，请用 --server update。"))
    found = look(server, t)
    if found["installed"]:
        raise Failed(t("That PC already runs an installation. Use --server update, or --server remove first.",
                       "那台电脑上已经装了一份。请用 --server update，或先用 --server remove 移除。"))
    try:
        folder = deliver(server, belongings(data), t)
    except BaseException:
        clean(server, t)
        raise
    was_running = runtime.running(settings.BASE)
    bots = runtime.snapshot(settings.BASE).get("bots", {}) if was_running else {}
    need = sum(bot.get("state") in ("online", "limited") for bot in bots.values()) or len(cli.enabled(data))
    note = settings.BASE / AWAY
    settings.atomic_write(note, server.host.encode("ascii"))  # From here on nothing on this computer starts a second copy.
    print(t("Moving. The buddies are away for a moment…", "开始搬家，伙伴们会离开一小会儿…"), flush=True)
    try:
        if was_running and cli.stop(t):
            raise Failed(t("The copy on this computer did not stop.", "这台电脑上的程序没有停下来。"))
        send(server, belongings(data))  # Once more, with what was written in the last seconds.
        result = switch(server, folder, need, t)
        if not result["up"]:
            raise Failed(t("They stay on this computer.", "伙伴们留在这台电脑上。"))
    except BaseException as exc:
        print(str(exc) or type(exc).__name__)
        try:
            server.run(HALT, timeout=60)
        except Failed:
            print(t("The server does not answer, so it may still be online. This computer stays off to avoid two copies. "
                    "Check with --server status.",
                    "服务器没有回应，它可能还在线。为免两边同时上线，这台电脑先不启动。请用 --server status 查看。"))
            return 1
        note.unlink(missing_ok=True)
        clean(server, t)
        if was_running:
            cli.start(t)
        return 1
    print(t(f"The server took over. The buddies were away for about {result['gap']} seconds.",
            f"服务器接手了，中间离线约 {result['gap']} 秒。"))
    if found["sleeps"]:
        print(t("That PC goes to sleep by itself, and then the buddies are offline. To change it, run there: ",
                "那台电脑会自动睡眠，睡着时伙伴们会离线。想改的话，在那台上运行：") + "powercfg /change standby-timeout-ac 0")
    return 0


def update(server, t, data):
    if not look(server, t)["installed"]:
        raise Failed(t("Nothing is installed there. Use --server install.", "那台电脑上还没有装，请用 --server install。"))
    # The settings on this computer count only when the buddies came from here.
    items = belongings(data, config_only=True) if data and away() == server.host else []
    result = switch(server, deliver(server, items, t), 1, t)
    if result["up"]:
        print(t(f"The new version is online. The buddies were away for about {result['gap']} seconds.",
                f"新版已上线，中间离线约 {result['gap']} 秒。"))
        return 0
    print(t("The previous version is back online.", "已退回上一版，上一版在线。") if result["back"] else
          t("The previous version is not confirmed online. Check with --server status.", "没能确认上一版在线，请用 --server status 查看。"))
    return 1


def status(server, t):
    found = server.run(STATUS, timeout=60)
    if not found["installed"]:
        print(t("Nothing is installed there.", "那台电脑上没有安装。"))
        return 3
    report = found["status"] if found["running"] and 0 <= found["age"] < 30 else {}
    if found["held"] and not found["running"]:
        print(t("Stopped by the operator. --server start brings them back.", "被要求停着。用 --server start 重新上线。"))
    else:
        print(runtime.describe(report, t))
    print(t("PC started", "电脑开机时间") + " · " + found["boot"])
    print(*("  " + line for line in found["log"]), sep="\n")
    return 0 if runtime.ready(report) else 3 if found["held"] else 1


def remove(server, t):
    """Bring the data back and clean the server. Nothing is deleted there before it is safe here."""
    if away() != server.host:
        raise Failed(t("The buddies did not move there from this computer.", "伙伴们不是从这台电脑搬过去的。"))
    server.run(HALT, timeout=60)
    files = server.run(FETCH)["files"]
    config = next((item["data"] for item in files if item["path"] == "config.secret"), None)
    if config is None:
        raise Failed(t("The server did not return its data. Nothing was deleted.", "服务器没有交回数据，什么都没删。"))
    kept = set()
    for item in files:
        path = settings.BASE / item["path"]
        if item["path"] in LOCAL_ONLY or not path.resolve().is_relative_to(settings.BASE) or ":" in item["path"]:
            continue
        content = base64.b64decode(item["data"])
        settings.replace(path, settings.protect(content) if item["secret"] else content)
        kept.add(path)
    # A member may have deleted a profile on the server. Another Discord server's folder never went there.
    for old in (settings.BASE / json.loads(base64.b64decode(config))["GUILD_ID"] / "profiles").glob("*.dat"):
        if old not in kept:
            old.unlink()
    (settings.BASE / AWAY).unlink(missing_ok=True)
    print(t("The data is back on this computer. Start the buddies with deploy.py --start.",
            "数据已回到这台电脑。用 deploy.py --start 让伙伴们上线。"))
    server.run(CLEAN)
    print(t("The server is clean.", "服务器已清理干净。"))
    return 0


def main(action, host, t, data=None):
    if sys.platform != "win32":
        print(t("This command needs Windows on both sides. See docs/HOSTING.md for Linux and macOS.",
                "这个命令两边都要是 Windows。Linux 和 macOS 请看 docs/HOSTING.md。"))
        return 2
    try:
        server = Server(away() or "" if host is None else host)
        if action == "install":
            return install(server, t, data)
        if action == "update":
            return update(server, t, data)
        if action == "remove":
            look(server, t)
            return remove(server, t)
        if action == "status":
            return status(server, t)
        look(server, t)
        if action == "stop":
            server.run(HALT, timeout=60)
            print(t("AI Buddies stopped.", "AI 伙伴已停止。"))
            return 0
        up = server.run(START)["up"]
        return status(server, t) or int(not up)
    except Failed as exc:
        print(exc)
        return 1
