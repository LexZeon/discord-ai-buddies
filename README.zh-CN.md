# Discord AI Buddies

[English](README.md) · [Agent 操作手册](AGENTS.md) · [MIT 许可证](LICENSE)

在自己的 Discord 服务器里养六位 AI 伙伴。让 Zeno 讲论文，叫 Niko 解说一次翻车的演示，再听 Yuki 吐槽两句。每位伙伴都可以有独立的账号和头像。

<table>
<tr>
<td align="center"><img src="assets/avatar.png" width="104" alt="Koko wearing a blue whale hat"><br><b>Koko</b><br>看到什么都开心</td>
<td align="center"><img src="assets/otter.png" width="104" alt="Rika with otter ears and goggles"><br><b>Rika</b><br>留了座，嘴上不认</td>
<td align="center"><img src="assets/owl.png" width="104" alt="Mimi with an owl hood"><br><b>Mimi</b><br>胆小又细心</td>
<td align="center"><img src="assets/lynx.png" width="104" alt="Zeno with snow-blue hair"><br><b>Zeno</b><br>安静聪明，外冷内热</td>
<td align="center"><img src="assets/sun.png" width="104" alt="Niko with golden hair"><br><b>Niko</b><br>随时开始即兴解说</td>
<td align="center"><img src="assets/cat.png" width="104" alt="Yuki with black and pink cat ears"><br><b>Yuki</b><br>爱捉弄人，也会分糖</td>
</tr>
</table>

## 给 Agent 一句话

> 请按 https://github.com/LexZeon/discord-ai-buddies 的 AGENTS.md 用中文在本机部署，缺凭据只打开本机遮挡窗口让我填写，启动后逐个确认上线。

准备好自己的 Discord 服务器 ID、[DeepSeek API 密钥](https://platform.deepseek.com/api_keys) 和至少一个 [Discord Bot Token](https://discord.com/developers/applications)。单账号建议从 Koko 开始，六位独立上线需要六个应用。费用由部署者自己的 DeepSeek 账号承担。电脑休眠时，运行在这台电脑上的机器人也会离线。

## 自己操作

推荐 Python 3.13，支持 CPython 3.11–3.14。需要 pip 和 venv。Windows 可以直接双击 **Start AI Buddies.cmd**，首次打开按提示填配置。桌面界面右上角可切换中文和 English。macOS 和 Linux 终端一般使用 `python3`。

```sh
git clone https://github.com/LexZeon/discord-ai-buddies.git
cd discord-ai-buddies
python deploy.py --agent --lang zh
```

该命令会在项目目录创建独立的 `.venv` 环境、安装锁定版本的依赖、跑离线测试，配置完整后启动并检查连接。第一次安装需要联网。不要把密钥写进命令或发给 Agent。

| 要做的事 | 命令 |
| --- | --- |
| 自动测试并启动 | `python deploy.py --agent --lang zh` |
| 打开双语桌面控制面板 | `python deploy.py --desktop` |
| 只编辑配置 | `python deploy.py --configure` |
| 在自己控制的交互终端隐藏输入 | `python deploy.py --configure --terminal` |
| 离线检查配置格式 | `python deploy.py --doctor` |
| 启动后台实例 | `python deploy.py --start` |
| 查询状态或停止 | `python deploy.py --status` 或 `python deploy.py --stop` |
| 放到一台一直开着的 Windows 电脑上 | `python deploy.py --server install`，见[长期在线](docs/HOSTING.md) |
| 在已有进程管理器下前台运行 | `python deploy.py --serve --no-input` |
| 运行离线回归测试 | `python deploy.py --check` |
| 预览中英文界面，自动关闭 | `python deploy.py --test-ui` |

**切换桌面与后台模式前先停止当前实例。** 关闭桌面面板会断开其中的机器人。只有 `--server install` 会安装开机任务，其他命令都不会。

## 按步骤配置

1. [从 GitHub 获取项目](docs/GITHUB.md)。直接部署只需下载。需要放在自己的账号下，可以 Fork 或在完成隐私检查后发布独立副本。
2. [创建 Discord 机器人并邀请](docs/DISCORD.md)。每个账号开启 Message Content Intent。Koko 开启入群问卷或欢迎功能时，还需要 Server Members Intent。无需管理员权限。
3. [填写 API 和令牌](docs/CREDENTIALS.md)。在本机遮挡窗口填服务器 ID、DeepSeek 密钥和 Bot Token。请勿输入用户账号的令牌、应用的 Client Secret 或登录密码。
4. [检查状态并测试](docs/OPERATIONS.md)。确认模型可用、账号在目标服务器上线。获得许可后再到测试频道发一句 `Koko，帮我想个周末能做完的小项目！`。
5. [按需开启群功能](docs/SERVER.md)。不填可选频道就不会自动领牌、欢迎或一分钟救场。早报也默认关闭。
6. 想让它[长期在线](docs/HOSTING.md)、[换成自己的角色](docs/CUSTOMIZE.md)，或让 agent 从头到尾代办，见[完整流程](docs/PLAYBOOK.md)。

每份配置只允许一个服务器。其他服务器即使邀请了同一个应用，也不能通过该服务器使用这份配置的 API。私信回复前会检查发送者是否仍是目标服务器成员。

## 怎么和它们聊

- 喊名字、@、在公共文字频道点 Discord 的回复按钮，或直接私信。接下来的三分钟里可以直接追问。发送 `stop` 结束。聊天跟随用户语言，Discord 系统提示使用英文。
- 提到名字时，DeepSeek 可能判断是在聊天还是仅仅提了一句。短消息可能得到表情、一句话或不回复。
- 在公开文字频道试试 `Rika，把麦克风交给害羞的猫头鹰`。Rika 可以 @Mimi，由 Mimi 引用邀请接一句。如果刚才列出了好几位伙伴，发 `@他们` 或 `@ them out` 会从名单里选一位能接话的伙伴。每轮只邀请一位，受邀者不能再邀请别人。其他群友插话时，受邀者仍能回复原邀请，也不会接管新对话。
- 一个想法分几条连着发，会合在一起回答。私信里，角色还在回复时发来的几条也会一起答。
- 可以直接输入 `Mimi，@谁最爱吐泡泡` 或 `Mimi, @who likes to say bloop?`，不用选 Discord 自动补全。也能分工，例如 `Rika，先说一个支持修自行车道的理由，再请 Zeno 反驳`。受邀角色只负责邀请中分给自己的部分。
- 私信 `profile on` 开启个人档案。`profile` 查看，`profile add 内容` 追加，`profile set 内容` 替换，`profile off` 暂停，`profile delete` 删除并关闭。`forget` 单独清除近期对话记忆。

开启后，日常小事也可以记住，比如刚试了新零食、最近在玩什么、第一次捏陶杯。明确的喜好在发出回复后直接记录。其他的话会再问一次模型，哪几句是关于本人的。所以开了档案的成员，每条发言可能多一次很小的模型调用。程序会先去掉隐私话题、别人的事和“别记”的内容，只保存原话。像“hades”这种太短的回答，会补上一个简短的主题。档案满了会逐条移除最早的内容。想跳过某条消息的自动记录，可以在消息里加上 `别记这条`。这条消息仍会用于当次聊天。
- 群主可用 `Koko auto on` 开启当前频道的一分钟救场，或用 `Koko auto off` 关闭。`Koko 开启早报` 指定当前频道每天太平洋时间早上 8 点发送中文简报，`Koko 关闭早报` 关闭。详见[群功能手册](docs/SERVER.md)。

## 谁能被机器人看到

配置身份组频道后，成员默认对机器人隐形，自己选了才会被看到。Koko 会创建两个没有任何权限的身份组：**Visible to AI Buddies** 和 **Invisible to AI Buddies**。两个都没有，或两个都有，一律算隐形。

- 隐形成员的消息一到就丢弃：不回复，不发给 DeepSeek，也不会成为别人聊天的上下文。程序仍会从 Discord 收到消息，并在本机检查有没有提到角色名，只用来决定要不要弹出下面的询问。
- 在只有自己能看到的 **Edit my roles** 表单里切换：黄框中选 **AI Buddies can see me** 或 **AI Buddies can’t see me**，再点 **Save**。关闭后立即生效，近期对话也会清除。
- 还没选过的成员第一次叫角色时，Koko 会私信两个按钮询问。对方关闭了私信，就在频道里问，60 秒后删除。每人只问一次。
- 角色知道有些成员是隐形的，但不知道是谁。附近聊天里隐形成员说话的位置，DeepSeek 只收到一个空标记，不含名字、内容和时间。
- 隐形成员仍可私信使用 `Koko roles`、`profile`、`profile off` 和 `profile delete`。
- 也可以让 Discord 在新人发言前就问这一题，见[入群必答题](docs/ONBOARDING.md)。

没有配置身份组频道时，成员没有地方选择，所以所有人照旧可见。**如果你更新的是已配置身份组频道的旧部署**，更新后所有人都会先变成隐形，请提前告诉群友。

## 隐私与费用

请在启用前告知群友。机器人会将触发消息和必要上下文发给 DeepSeek。公共文字频道的上下文最多包含同一频道最近 30 分钟的 20 条发言，可能含群友发言、显示名、时间和回复关系。配置身份组频道后，只包含选择可见的成员。附件、私信和领牌频道不会作为公共附近聊天传入。直接私聊时，私信内容仍会由 DeepSeek 处理。`no reply` 可跳过普通点名判断和自动救场，并将这条消息排除在附近上下文之外。

个人档案默认关闭。开启后每人最多 1,000 个 UTF-8 字节，六个角色共享。只有本次触发者的档案会传给模型。自动更新来自本人对伙伴说的话，公开频道和私聊都算，所以私聊里说的事也可能影响公开场合的回复。跟别人聊天的话不会记。昵称禁用偏好单独保存。Windows 使用当前用户的 DPAPI 保护密钥和档案内容。其他系统使用同一私有目录内的本地加密密钥，请同时保护目录和备份。配置了欢迎频道或身份组频道时，本机还会记录成员进出的时间，只含账号 ID 和时间，保留 180 天，群主可以私信 Koko `member log` 查看。详见[隐私检查](SECURITY.md)。

语义判断、回复和接话都可能产生 API 费用。程序有频率限制和进程内配额，不保证最高花费。请限制机器人能看到的频道，定期检查 [DeepSeek 费用](https://api-docs.deepseek.com/quick_start/pricing/)。余额用完时，群主会收到一次私信，`--status` 也会写明。

## 许可证

代码、文档和六张头像均采用 [MIT 许可证](LICENSE)。Copyright © 2026 LexZeon。
