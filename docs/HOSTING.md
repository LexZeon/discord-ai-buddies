# Keep it running · 长期在线

[Agent index](../AGENTS.md) · [Playbook](PLAYBOOK.md) · [Operations](OPERATIONS.md)

`python deploy.py --start` keeps the buddies online until the host sleeps, restarts or signs out. This page adds an automatic start. It is optional and changes the host, so get the operator’s approval first. The deployment command never does this by itself.

默认启动方式在电脑睡眠、重启或退出登录后会停。本页教你加上自动启动。这会改动部署者的电脑，要先征得同意。

## Before you add it · 先做这几步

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

The Windows settings were checked by building the task object and by running the hidden command without credentials, which exits 2 as documented. The task was not registered. The Linux and macOS files are templates that have not been run on those systems by the author. Verify them on the host before you rely on them.

Windows 的参数核对过，但没有真的注册过任务。Linux 和 macOS 是模板，作者没有在对应系统上跑过，请在目标机器上验证。
