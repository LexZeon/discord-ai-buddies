# Deploy Discord AI Buddies

This file is the deployment runbook for coding agents. Keep this installation separate from any other server. Use the operator’s language. The project owner supplies no shared API key or hosted service.

## Shortest path

For a normal local deployment, the command after cloning is `python deploy.py --agent --lang en` or `python deploy.py --agent --lang zh`. It combines steps 2–4 and exits without a duplicate start when an instance already holds the lock. Use the separate steps below for diagnostics and other launch modes.

新部署从 `python deploy.py --agent --lang zh` 开始。先读[完整部署路线](docs/DEPLOY.md)，遇到缺项就查下面对应的操作手册。任何凭据都只能通过部署者自己的安全输入方式提供。不要让部署者把密钥发到聊天中。

| Operator task / 任务 | Runbook / 手册 |
| --- | --- |
| Full playbook with questions, expected output and fixes / 完整流程，含提问清单和逐项对策 | [Playbook](docs/PLAYBOOK.md) |
| Commands for each kind of host / 各种主机的命令 | [Deployment](docs/DEPLOY.md) |
| Clone, fork or publish / 获取项目、派生与发布 | [GitHub](docs/GITHUB.md) |
| Create accounts, select intents and invite / 创建机器人、开启权限并邀请 | [Discord](docs/DISCORD.md) |
| Enter and rotate credentials / 填写 API 和轮换密钥 | [Credentials](docs/CREDENTIALS.md) |
| Manage channels, roles, news and memory / 频道、身份组、早报和记忆 | [Server setup](docs/SERVER.md) |
| Ask newcomers one question before they can talk / 入群必答题 | [Onboarding](docs/ONBOARDING.md) |
| Run on a PC that stays on, start after a reboot, update from afar / 放到一直开着的电脑、重启后自动上线、远程更新 | [Hosting](docs/HOSTING.md) |
| Change personalities, numbers or names / 改性格、数值和名字 | [Customize](docs/CUSTOMIZE.md) |
| Verify, diagnose, update and roll back / 验收、排错、更新和回退 | [Operations](docs/OPERATIONS.md) |
| Keep personal data out of Git / 发布前隐私检查 | [Security](SECURITY.md) |

1. Work in a dedicated local clone of `https://github.com/LexZeon/discord-ai-buddies.git`. Reuse an existing clone after checking the remote and local changes. Keep private data outside Git. Use CPython 3.11–3.14 with venv and pip, preferably 3.13. On Windows use `python` or `py -3`. On macOS and Linux use `python3`. With uv installed, `uv run --no-project --python 3.13 python deploy.py --check` also works.
2. Run `python deploy.py --status`. Exit 3 means stopped. A running instance with an incomplete health check needs diagnosis. Never start a second copy, reset tokens, replace a live installation or stop unrelated processes.
3. Run `python deploy.py --check`. This builds `.venv` and runs the offline tests with fake identities. Initial dependency installation needs PyPI. If tests fail, report the failure before starting any bot.
4. Run `python deploy.py --start --lang en` or `python deploy.py --start --lang zh`, as a foreground command with enough time for the owner to fill in a local form. The launcher starts one background process, checks the DeepSeek model list and waits for Discord readiness. It can take about a minute after setup. Use `--desktop` instead of `--start` when the owner specifically wants the visible bilingual control panel. Keep the panel process alive.
5. Run `python deploy.py --status` again. Report each connected character, limited intents, missing invitations and any remaining owner actions. Only report success when the model is available and all configured accounts joined the intended guild. If an invite is needed, show that bot’s generated Discord link to the operator, let them complete authorization, then recheck status. Limit test posts to an explicitly approved channel.

## Credentials and scope

- The installer needs the numeric Discord server ID, one DeepSeek API key and one distinct Discord **bot token** per configured account. Koko alone supports a single-account trial. Six separate Discord identities and peer mentions require six applications. Use the included avatars only if the owner wants them.
- Use the local masked form, a private terminal the owner can operate, or an existing secret manager. Never ask for credentials in chat. Never print the environment, inspect a token, put one in a command line, capture the setup screen while secrets are being entered, or commit local state. Screenshots, pasted conversation logs and example files are never credentials.
- Remote host without a local display or interactive terminal? Have the owner inject the documented `BUDDIES_*` variables on that host. Run `python deploy.py --doctor --no-input` and `python deploy.py --start --no-input`. If credentials are missing, stop at configuration and list only missing field names. Never guess IDs.
- Keep the optional channels blank unless requested. A roles channel opts into Koko managing up to 18 self-selected roles, posting a picker and opt-in visibility: every member is invisible to the bots until they choose otherwise. Tell the owner before adding one to, or updating, a running installation. A welcome channel opts into join greetings. A test channel opts into unanswered-message handling there. Do not request Administrator.
- For initial application creation and privileged intents, use the [Discord setup guide](README.md#discord-setup) or [中文指南](README.zh-CN.md). The owner controls developer accounts, bot invitations, privileged intents and API costs.

## Operations

- `python deploy.py --doctor` checks configuration locally. `--configure` changes local settings when stopped. `--serve --no-input` runs in the foreground under an existing process manager. `--stop` requests an orderly shutdown. None of these install a service, login hook or startup task. `--server install` does, on a Windows PC, and so do the templates in [Hosting](docs/HOSTING.md). Use them only with the approval of the operator and of the owner of that PC.
- For a separate server, use separate app tokens, key and `BUDDIES_HOME`. Retain the same value for all lifecycle commands. An owner-approved update consists of checking for local changes, stopping this instance, fast-forwarding the clean checkout, rerunning `--check` and starting again.
- “The buddies run on a server” means they moved. Use `--server status`, `--server update` and `--server stop` for that installation. Never delete the note to start a second copy here.
- Report what you verified. Offline tests, a running process, a Discord connection and a successful chat are different results.
