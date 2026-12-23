# End-to-end deployment · 完整部署路线

[Agent index](../AGENTS.md) · [Step-by-step playbook](PLAYBOOK.md) · [中文首页](../README.zh-CN.md) · [English](../README.md)

## Send only this sentence to your agent · 复制给 Agent

> 请按 https://github.com/LexZeon/discord-ai-buddies 的 AGENTS.md 在本机完整部署，中文界面，缺凭据只在本机遮挡窗口让我填，最后逐个报告机器人是否上线。

> Deploy https://github.com/LexZeon/discord-ai-buddies here using AGENTS.md, ask me for credentials only through a masked local form, then check every configured buddy and report readiness.

## Agent workflow

The table is the overview. The [playbook](PLAYBOOK.md) has the questions to ask, every expected output and what to do when a step fails.

| Checkpoint | What to do | Evidence to collect |
| --- | --- | --- |
| 1 · Host | Select the machine that should stay online. Inspect the project folder, Git, Python and Tk availability. | Python version, operating system and intended launch mode. |
| 2 · Source | Follow [GitHub](GITHUB.md). If a checkout exists, verify it belongs to this project before reusing it. | Current commit only. Avoid printing a private remote containing credentials. |
| 3 · Identity | Follow [Discord](DISCORD.md). Confirm the target server and one application per independent avatar. | Character names, required intents and invitation status. |
| 4 · Credentials | Follow [Credentials](CREDENTIALS.md). Open the real setup dialog for the owner or use an existing secret store. | Presence of required fields only. |
| 5 · Start | Run `python deploy.py --agent --lang en`. Handle only the missing prerequisites. | Test result, model preflight and one line per configured account. |
| 6 · Verify | Run `python deploy.py --status`. If the owner authorized a test post, follow [Operations](OPERATIONS.md). | Whether Discord connected, whether a real reply arrived and any reduced functionality. |
| 7 · Optional features | Add badges, join greetings, automatic replies or a digest only when requested. | Explicit choices and where they apply. |
| 8 · Handoff | Explain start, stop, updates and host sleep. | No credentials, account IDs, clipboard contents or private messages in the report. |

## 中文操作流程

1. **选主机。** 在实际需要运行机器人的电脑或服务器操作。首次用本机部署即可。笔记本休眠、关机或退出登录可能中断运行。GitHub 存放源码，上传仓库本身不会保持机器人在线。
2. **获取项目。** 在独立目录下载或克隆。[GitHub 手册](GITHUB.md) 说明怎么复用已有目录、派生仓库或发布改版。只部署无需创建新仓库，也无需提供 GitHub Token。
3. **先开一个账号。** 推荐 Koko。按 [Discord 手册](DISCORD.md) 创建应用、上传可选头像、打开权限并邀请。已有应用可直接复用，请先确认部署者有权使用，避免覆盖另一台主机的机器人。
4. **执行一条命令。** 在仓库根目录运行 `python deploy.py --agent --lang zh`。脚本会先完成回归测试。缺配置时等本机用户在遮挡窗口填完并保存。请勿读剪贴板、录屏、截取凭据窗口或请求用户把 Token 发到聊天里。
5. **核对上线。** 运行 `python deploy.py --status --lang zh`。如果出现邀请链接，交给服务器所有者核对权限并完成 Discord 授权。等待重新检查，不要为了授权反复生成 Token。
6. **做一次可验证的验收。** 按 [运维手册](OPERATIONS.md) 区分依赖安装、模型可见、Discord 就绪、真实回复。只在得到明确允许的测试频道发消息。没做真实聊天测试就说明未验证。
7. **再考虑扩展。** 六个独立角色需要六个应用。身份组、欢迎、早报和一分钟接话的范围见[服务器设置](SERVER.md)。新建服务器默认留空所有可选频道。

## Host commands · 主机命令

Windows PowerShell, from a new parent directory · 在新目录下执行

```powershell
git clone https://github.com/LexZeon/discord-ai-buddies.git
Set-Location -LiteralPath discord-ai-buddies
python --version
python deploy.py --agent --lang zh
python deploy.py --status --lang zh
```

macOS or Linux with a local terminal · macOS 或 Linux 本人操作的交互终端

```sh
git clone https://github.com/LexZeon/discord-ai-buddies.git
cd discord-ai-buddies
python3 --version
python3 deploy.py --agent --terminal --lang en
python3 deploy.py --status
```

Headless host with credentials already injected · 已通过密钥管理器配置的后台主机

```sh
python3 deploy.py --doctor --no-input
python3 deploy.py --agent --no-input
python3 deploy.py --status
```

For a process supervisor, use `python3 deploy.py --check` during installation, then set the foreground command to `python3 deploy.py --serve --no-input`. Persist the owner-only data directory independently of the checkout. Never run a foreground worker and a background worker for the same credentials.

如已有进程管理器，在安装阶段执行 `python3 deploy.py --check`，服务启动命令设成 `python3 deploy.py --serve --no-input`。使用持久化的私有目录，不要把同一套令牌交给两个进程。不要擅自开通付费主机或创建自动启动任务。要让一台 Windows 电脑一直运行，用 `python deploy.py --server install`，见[长期在线](HOSTING.md)。

If Python is missing but uv is available, run `uv run --no-project --python 3.13 python deploy.py --agent`. If neither is installed, use [Python downloads](https://www.python.org/downloads/) or the host’s approved package manager. Linux distributions may provide venv and Tk separately. A remote agent without access to the owner’s display should use `--no-input` and the host’s secret store.

## Completion report · 验收报告

```text
Source / 版本          <short commit>
Runtime / 运行方式      <desktop | background | foreground>
Tests / 测试           <passed count or failure>
DeepSeek / 模型        <available | failed | not checked>
Discord / 账号         <character → online, limited, needs invite, offline>
Chat / 真实对话         <tested in approved channel | not tested>
Optional / 可选功能     <enabled features only>
Next action / 待处理    <owner action if needed>
```
