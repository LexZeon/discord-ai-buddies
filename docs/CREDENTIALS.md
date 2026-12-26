# API keys and tokens · 密钥填写手册

[Agent index](../AGENTS.md) · [Discord setup](DISCORD.md) · [Security](../SECURITY.md)

## What the owner enters · 谁来填写什么

| Field in the local form | Where to find it | 用途 |
| --- | --- | --- |
| Server ID / 服务器 ID | Discord server menu → Copy Server ID | 限定唯一允许使用的群 |
| DeepSeek API key / DeepSeek API 密钥 | [DeepSeek API Keys](https://platform.deepseek.com/api_keys) → Create new API key | 调用语言模型，由部署者的账号计费 |
| Koko, Rika, Mimi, Zeno, Niko or Yuki bot token | [Discord Applications](https://discord.com/developers/applications) → matching application → Bot | 登录对应的 Discord 机器人 |
| Welcome channel ID | Optional public chat channel | 允许发新人欢迎消息 |
| Roles channel ID | Optional dedicated roles channel | 允许创建自选身份组和发布领牌消息 |
| Auto-reply channel ID | Optional public test channel | 单独开启一分钟无人回复处理 |

**To the agent:** Let the operator handle secrets locally. Do not watch credential entry, read clipboard history, collect screenshots, echo variables, inspect the vault or send credential values to a model. A public repository contains zero working credentials.

**给 Agent 的要求**　只打开本机配置界面，告诉部署者每个字段的用途，随后等对方自行填写。不要让部署者把密钥发到对话框。不要读取剪贴板、拍摄凭据页面、列出所有环境变量或把配置文件发给模型。

## Desktop · 桌面版

1. Run `python deploy.py --configure --lang en` or `python deploy.py --configure --lang zh`. This opens only the configuration form. If a copy is running, arrange a maintenance stop first. When using `--agent` the same form opens automatically if required data is missing.
2. In the left column enter the numeric server ID. Open **DeepSeek keys** and create a dedicated key for this installation. Return to the form and paste only the key into **DeepSeek API key**. The program supplies the authorization header. Leave the three channel IDs blank for a quiet first run.
3. In the right column paste the token from each application’s Bot page. A single Koko token is enough to begin. Do not paste an Application ID, Public Key, OAuth client secret, account password or a Discord user token.
4. Use **Save locally**. A saved token appears as a “Saved” label only. Blank token fields keep their previous value. Type a single `-` to remove a saved token while retaining another configured account. Blank optional channel fields clear those channel choices. Environment-supplied fields are locked.
5. Run `python deploy.py --doctor`, then `python deploy.py --start`. The doctor checks format only. Startup checks the [DeepSeek model list](https://api-docs.deepseek.com/api/list-models/) before opening Discord. If the account runs out of credit, `--status` says so and the server owner gets a DM. Check [model pricing](https://api-docs.deepseek.com/quick_start/pricing/) and [error codes](https://api-docs.deepseek.com/quick_start/error_codes/).

中文步骤

1. 在项目目录执行 `python deploy.py --configure --lang zh`。如果机器人已运行，先协调停机。用 `--agent` 自动部署时，缺必填项也会打开同一个窗口。
2. 左边第一栏填写服务器 ID。点“管理 DeepSeek 密钥”进入官方平台。使用自己的账号，为这个项目创建一把专用 API 密钥。将完整密钥粘进 DeepSeek 一栏，前后不用加引号、空格或 `Bearer`。三个可选频道首次可以留空。
3. 右边按角色填写各自的 Discord Bot Token。只有一把时，推荐填 Koko。每个角色使用不同的应用。不要把用户密码、验证码、应用 ID 或 OAuth Client Secret 填进去。
4. 点击“加密保存”。之前的密钥只显示“已保存”。密钥框留空会保留旧值，输入单独一个 `-` 可移除该项。需要保留至少一位角色。可选频道 ID 留空会清除该项。环境变量提供的字段在表单中锁定。
5. 执行 `python deploy.py --doctor --lang zh` 检查格式，再执行 `python deploy.py --start --lang zh`。看到“模型可用”表示能读到指定模型，实际生成还需账号有余额。余额用完时，`--status` 会写明，群主也会收到私信。不要自动替用户充值。

## Private terminal or secret manager · 终端和无界面服务器

On a private terminal that the owner controls, `python3 deploy.py --configure --terminal` asks for the server ID, optional channel IDs, DeepSeek key and six token slots. Press Enter to keep a value or skip an optional field. Input for secrets is hidden. Abort if the terminal cannot disable echo. Do not enter secrets in a terminal shared with an agent or recorded by a third party.

在云主机、远程 Agent 或没有屏幕的机器上，请部署者在平台的密钥管理器中设置下面的变量。配置完成后让应用进程继承这些变量，再执行检查。不要将密钥写入 Shell 命令、GitHub 仓库、聊天、工单或公开日志。

| Key | Required |
| --- | --- |
| `BUDDIES_GUILD_ID` | Always · 必填 |
| `BUDDIES_DEEPSEEK_API_KEY` | Always · 必填 |
| `BUDDIES_KOKO_TOKEN` | At least one account · 以下六选一或多选 |
| `BUDDIES_RIKA_TOKEN` | Optional |
| `BUDDIES_MIMI_TOKEN` | Optional |
| `BUDDIES_ZENO_TOKEN` | Optional |
| `BUDDIES_NIKO_TOKEN` | Optional |
| `BUDDIES_YUKI_TOKEN` | Optional |
| `BUDDIES_GENERAL_CHANNEL_ID`, `BUDDIES_ROLES_CHANNEL_ID`, `BUDDIES_TEST_CHANNEL_ID` | Optional, separate choices · 自选 |
| `BUDDIES_HOME` | Optional absolute path to private persistent state outside the repo |
| `DEEPSEEK_MODEL` | Optional model ID. Default `deepseek-flash` |
| `BUDDIES_LANG` | Optional operator interface setting. `en` or `zh` |

```sh
python3 deploy.py --doctor --no-input
python3 deploy.py --agent --no-input
python3 deploy.py --status
```

Variables take precedence over local settings and remain outside the saved file. An explicitly empty variable clears a field for that process. The launcher does not read `.env`. If you switch accounts or hosts, re-enter credentials locally.

## Rotation · 更换密钥

Plan a short stop, use the provider’s key controls, update the owner’s secret store or local setup, restart and recheck. Revoke superseded keys. A suspected leak warrants immediate revocation and incident review. A Discord token reset invalidates the former token. If other operators share an application, coordinate with them first.

正常轮换时先安排短暂停机，再在官方后台更换密钥，更新本机或平台配置，启动复查，撤销旧密钥。若怀疑已泄露，立即撤销或重置受影响的凭据，检查使用记录和提交历史。完整流程见[隐私检查与处置](../SECURITY.md)。
