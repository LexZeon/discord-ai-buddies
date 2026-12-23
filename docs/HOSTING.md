# Keep it running · 长期在线

[Agent index](../AGENTS.md) · [Playbook](PLAYBOOK.md) · [Operations](OPERATIONS.md)

`python deploy.py --start` keeps the buddies online until the host sleeps, restarts or signs out. This page adds an automatic start. It is optional and changes the host, so get the operator’s approval first. Plain `--start` and `--agent` never do this.

| Host · 主机 | Use · 用法 |
| --- | --- |
| A Windows PC that stays on · 一直开着的 Windows 电脑 | [Windows server](#windows-server--一台一直开着的-windows-电脑), one command. 一条命令 |
| Your own Windows PC, only while you are signed in · 自己登录时才运行 | [Scheduled task](#windows--计划任务) |
| Linux or macOS | [systemd](#linux--systemd-user-service) or [launchd](#macos--launchd) |

默认启动方式在电脑睡眠、重启或退出登录后会停。本页教你加上自动启动。这会改动部署者的电脑，要先征得同意。

## Windows server · 一台一直开着的 Windows 电脑

Turns a spare PC into the home of the buddies. They start with Windows before anybody signs in, come back within a minute after a crash and can be updated from your own computer. The server needs no Python, no Git and no open port.

把一台闲置电脑变成伙伴们的家。Windows 一启动就上线，不用有人登录。崩溃后一分钟内自己回来，还能从你的电脑远程更新。那台电脑不用装 Python 和 Git，也不开放端口。

**Ask first · 先问清楚**

- The owner of that PC agrees. An administrator of it can read the bot tokens and profiles stored there. 那台电脑的主人要同意。它的管理员能读到上面的令牌和档案。
- It stays on, plugged in and awake. 那台要一直开着、插着电、不睡眠。
- Both PCs run Windows. The buddies already work on your computer with `--start`. 两边都是 Windows，伙伴们已经能在你的电脑上正常上线。

**Two ways · 两种装法**

| | Where to run it · 在哪里运行 |
| --- | --- |
| On the server itself · 就装在这台电脑 | An administrator terminal in the project folder. Leave out `--host`. 用管理员终端，不写 `--host`。 |
| On another PC · 装到另一台电脑 | Your computer, if `ssh NAME` opens that PC without a password and with administrator rights. [agent-pc-link](https://github.com/LexZeon/agent-pc-link) can set this up. 先让 `ssh NAME` 能免密码连上那台的管理员账号，可以用 agent-pc-link 设置。 |

```sh
python deploy.py --server install --host NAME
python deploy.py --server status
```

`install` runs the offline tests, sends the program with its own Python, tries it on the server without going online, and only then stops the copy on this computer and lets the server take over. If the server does not get every account online, it is cleaned and the buddies start here again.

安装会先跑离线测试，把程序和它自己的 Python 传过去，在那边试跑但不上线，全部通过才让这台下线、那台接手。没接成就清掉那边的文件，这台重新上线。

| Command · 命令 | Effect · 作用 |
| --- | --- |
| `python deploy.py --server status` | Accounts, last start of the PC and the last log lines. Exit 0 means all online. 查看是否在线、开机时间和最近记录 |
| `python deploy.py --server update` | Installs the code of this folder, and the settings saved here with `--configure`. A failed update returns to the previous version. 换上这个文件夹里的代码和本机保存的配置，失败自动退回 |
| `python deploy.py --server stop` | Off until `start`, also after a restart. 停下，重启后也不会自己上线 |
| `python deploy.py --server start` | Back online. 重新上线 |
| `python deploy.py --server remove` | Brings the profiles and settings back here and deletes everything on the server. Then run `--start`. 把数据带回来并清空那台，再用 `--start` 在本机上线 |

The host name is remembered after `install`. While the buddies live on a server, `--start` and `--desktop` refuse to open a second copy here. Two copies with the same tokens would answer twice.

装好后会记住主机名。伙伴们在服务器上时，这台电脑的 `--start` 和 `--desktop` 不会再开第二份，免得重复回复。

**On the server · 那台电脑上有什么**

- Program: `C:\Program Files\DiscordAIBuddies`, the last three versions. Task: **Discord AI Buddies Server**, run by LOCAL SERVICE, a built-in account with few rights.
- Data: `C:\Windows\ServiceProfiles\LocalService\AppData\Local\DiscordAIBuddies`. Keys and profile notes are encrypted for that PC and the folder is closed to ordinary accounts. `run-log.txt` holds start, stop and error times without any message or name.
- To stop it from sleeping while plugged in, with the owner’s approval: `powercfg /change standby-timeout-ac 0`.
- After a power cut the PC must turn itself on. That is a BIOS setting, and a laptop battery covers short cuts.
- If the server does not answer, check that it is on and in the same network, then `ssh NAME hostname`.
- An x64 server cannot run Python for ARM. The command says so and explains how to rebuild `.venv`.

程序在 `C:\Program Files`，留最近三版。数据在系统自带的低权限账号 LOCAL SERVICE 的文件夹里，密钥和档案按那台电脑加密，普通账号打不开。`run-log.txt` 只记启动、停止和出错的时间，不含聊天和名字。不想让它插着电睡眠，先征得主人同意，再运行上面的 `powercfg`。

## Before you add a start-up entry by hand · 手动添加前先做这几步

1. `python deploy.py --check` has passed, so `.venv` exists.
2. `python deploy.py --doctor --no-input` exits 0 **under the same user account** that will run it. Saved credentials are locked to that account.
3. A normal `--start` worked and a buddy answered.
4. `python deploy.py --stop`. One set of tokens must never run twice.

A supervisor runs the foreground command `--serve --no-input`. It exits 0 after a requested stop, 1 when DeepSeek or Discord is unavailable and 2 when the configuration is incomplete. Short network drops are handled inside the process.

## Windows · 计划任务

Starts at sign-in, hidden, as the current user. Run it in PowerShell from the project folder. No administrator rights are needed for your own account on most computers.

```powershell
$repo = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute "$repo\.venv\Scripts\pythonw.exe" -Argument '-I -B -X utf8 app\cli.py --serve --no-input' -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName 'Discord AI Buddies' -Action $action -Trigger $trigger -Settings $settings
Start-ScheduledTask -TaskName 'Discord AI Buddies'
```

- The five-minute repetition starts it again after a crash or when the network was not ready at sign-in. While it runs, extra starts are ignored.
- `ExecutionTimeLimit` zero matters. The Windows default ends a task after three days.
- To stop it, first `Disable-ScheduledTask -TaskName 'Discord AI Buddies'`, then `python deploy.py --stop`. Otherwise it comes back within five minutes.
- To remove it, stop it as above and run `Unregister-ScheduledTask -TaskName 'Discord AI Buddies'`.
- A sleeping computer is offline. Changing the sleep setting is the operator’s choice.

停用时先禁用计划任务，再运行 `--stop`，否则五分钟内会自己再起来。电脑睡眠时机器人不在线。

## Linux · systemd user service

A user service can read the credentials saved by the same user. Clone the project to `~/discord-ai-buddies` or change the two paths.

```sh
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/ai-buddies.service <<'UNIT'
[Unit]
Description=Discord AI Buddies
StartLimitIntervalSec=0

[Service]
WorkingDirectory=%h/discord-ai-buddies
ExecStart=/usr/bin/env python3 deploy.py --serve --no-input
Restart=on-failure
RestartSec=60
RestartPreventExitStatus=2
TimeoutStopSec=45

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now ai-buddies
python3 deploy.py --status
```

- `loginctl enable-linger` keeps user services running after sign-out. It may ask for an administrator.
- Stop with `systemctl --user stop ai-buddies`. Remove with `systemctl --user disable --now ai-buddies` and delete the unit file.
- If the host has a secret store, inject `BUDDIES_*` variables from it. Do not write secrets into the unit file.

## macOS · launchd

```sh
cat > ~/Library/LaunchAgents/local.ai-buddies.plist <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.ai-buddies</string>
  <key>ProgramArguments</key><array>
    <string>$PWD/.venv/bin/python</string><string>-I</string><string>-B</string><string>-X</string><string>utf8</string>
    <string>$PWD/app/cli.py</string><string>--serve</string><string>--no-input</string>
  </array>
  <key>WorkingDirectory</key><string>$PWD</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>60</integer>
</dict></plist>
PLIST
plutil -lint ~/Library/LaunchAgents/local.ai-buddies.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.ai-buddies.plist
python3 deploy.py --status
```

Run it from the project folder. Avoid Desktop, Documents and Downloads, where macOS may block background access. Stop and remove it with `launchctl bootout gui/$(id -u)/local.ai-buddies`, then delete the file.

## Check it · 验证

1. `python deploy.py --status` exits 0.
2. Restart or sign out and in at a time the operator agreed to. Check again after two minutes.
3. Exactly one instance runs. `--start` on a running installation only prints its status.

## Update an installation with automatic start · 更新

1. Record `git rev-parse HEAD`. Tell members about a short break.
2. Download first, while the old version stays online: `git fetch` and review the changes.
3. Pause the supervisor, run `python deploy.py --stop`, then `git merge --ff-only origin/main` and `python deploy.py --check`. The check also installs changed dependencies.
4. Start the supervisor again and check `--status`. If it fails, return to the recorded commit as described in [Operations](OPERATIONS.md).

To keep the break short, run `--check` for the new commit in a second clone before you stop the old one. That clone needs no credentials.

## What has been tested · 验证情况

**Windows server.** On 2026-12-22 every `--server` command was run over SSH from one Windows 11 PC against another, an x64 laptop with Windows 11 Home, using made-up tokens and a stand-in for Discord and DeepSeek. The install came online, and a killed process was back after 40 seconds. An update that could not connect returned to the previous version by itself, and the repaired one went through. `stop`, `start` and `remove` worked. After `remove` no program, data or task was left and the test profile was readable on the first PC again. Not tested in that run: real Discord accounts, a restart of the server, installing without `--host`, Windows 10 and a home network that changes the server’s address.

2026-12-22 用两台 Windows 11 电脑通过 SSH 把所有 `--server` 命令实际跑了一遍，令牌是假的，Discord 和 DeepSeek 用替身。安装后能上线，强行结束进程 40 秒后自己回来，连不上的坏更新自动退回旧版，修好后更新成功，移除后没有残留，测试档案也带了回来。这次没有测：真实 Discord 账号、重启那台电脑、不写 `--host` 的本机安装、Windows 10，以及家里网络换地址的情况。

The sign-in task for Windows was checked by building the task object and by running the hidden command without credentials, which exits 2 as documented. The task was not registered. The Linux and macOS files are templates that have not been run on those systems by the author. Verify them on the host before you rely on them.

Windows 的参数核对过，但没有真的注册过任务。Linux 和 macOS 是模板，作者没有在对应系统上跑过，请在目标机器上验证。
