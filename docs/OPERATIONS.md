# Acceptance and recovery · 验收、排错和更新

[Agent index](../AGENTS.md) · [Setup](DEPLOY.md) · [Secrets](CREDENTIALS.md) · [Privacy](../SECURITY.md)

## Verify in order · 逐项验收

| Evidence | Confirms | Still unverified |
| --- | --- | --- |
| `python deploy.py --check` passes | Python, dependency imports and offline regression tests | Credentials and connectivity |
| `python deploy.py --doctor` exits 0 | Required fields and local format | Whether the providers accept the credentials |
| `python deploy.py --status` shows model available | The running process completed a model-list preflight, and DeepSeek has not refused a request since | Message delivery and future availability |
| A buddy shows online | The account reached the selected Discord server | Channel-specific permissions and generated replies |
| A test post gets an answer | That account can respond in that channel | Other accounts and other channels |

For `--status`, exit 0 means the current model preflight succeeded and all configured accounts are connected. An account marked limited is still connected. Report its unavailable features. Exit 1 indicates an incomplete or degraded startup, or that DeepSeek refuses every chat, exit 2 a configuration or environment problem, and exit 3 a stopped process.

`--check` 只测试程序本身，`--doctor` 只查本地格式。`--status` 的“模型可用”表示启动时读到了模型，角色“在线”表示已进入指定服务器。余额不足或密钥失效时会直接写出来，退出码为 1。能否实际回复还要核对频道权限。状态里如有“仅支持 @ 和私信”，需要明确告知限制。不要把进程已运行当成所有功能都已通过验收。

### Minimal live test · 最小真实测试

Only after the owner authorizes posts in a specific channel, use a human Discord account through the normal client. Bot-authored posts are ignored. Never automate a personal account through its token. Use fictional details, no real member profiles.

1. Send `Koko, invent a two-word name for a moon bakery.` Wait for a reply.
2. Use Discord **Reply**, turn the ping off, then ask `Why did you choose that name?` in the same public text channel. The targeted buddy should answer.
3. Within three minutes, ask `Can you make it shorter?` without naming the buddy. Keep other test turns out until the response arrives.
4. If six accounts are configured, test each by name. For a peer handoff, try `Koko, ask Zeno for a second opinion on this name.` Verify a clickable mention and at most one extra buddy response. Model choices may vary.
5. End with `stop`. For a profile test, use a consented disposable test account with an initially empty profile. In DM opt in, send one fictional preference in the approved public channel, inspect it by DM, then delete the test note. Do not overwrite another member’s existing data.

只在获准的频道用正常 Discord 客户端测试。先点名，再试关闭提醒的 Reply 和三分钟内不重复点名的追问。测试互相 @ 时观察是否是真正可点击的提及，以及有没有循环刷屏。档案只用空白的自愿测试账号，使用虚构偏好。无需把聊天原文、服务器截图、成员资料或密钥复制到报告里。

### Check a handoff · 核对角色接话

Use `python deploy.py --check` for simulated checks with fake accounts. To verify actual delivery in an approved test channel, wait for each exchange to finish before starting the next one.

| Example | Expected behavior | 预期表现 |
| --- | --- | --- |
| `Rika, who is the whale? Just the name.` | A name alone. No ping. | 只报名字，无人接话。 |
| `Mimi, start a story about a kite, then ask Zeno to finish it.` | Mimi opens the story and mentions Zeno. Zeno replies to the invitation with an ending. | Mimi 先写开头并提及 Zeno，Zeno 引用邀请写结尾。 |
| `Rika, @who says "bloop"?` | Type the @ as plain punctuation. Rika mentions Koko. Koko greets the member without continuing the story. | 手动输入普通 @ 字符。Rika 提及 Koko，Koko 以自己的口吻打招呼，不沿用旧故事。 |

Count the host reply, the clickable app mention and the guest's reply separately. A guest can join once per member turn. Confirm that the reply references the invitation. If it fails, record the step and the app version. Keep chat logs and tool arguments private.

分别核对首答、可点击的角色提及和受邀角色的引用回复。每条成员消息最多邀请一位搭档。遇到漏回时记录出错的步骤和应用版本，避免公开原始聊天与模型工具参数。

## Troubleshooting · 排错

For memory checks, start with an opted-in, disposable profile. Try a clear preference and a small completed activity in separate public turns. Check the byte count privately via a different buddy. A guess, a friend’s story, or a line marked `don’t save this` should leave it unchanged. A reply to the same account in DM can use the note without adding to it. Earlier posts are never imported. Inspect the count only in reports.

验证档案时先使用已同意测试的空白账号。在公开频道分别说一项喜好和刚完成的一件小事，私信另一位角色查看字节数。猜测、朋友的事和加了“别记这条”的消息都不应改变档案。私聊里说的喜好同样会记。保存在回复之后几秒内完成。旧消息不会补录，报告只写字节数。

| Symptom / 现象 | Recommended action / 处理 |
| --- | --- |
| No Python, venv or Tk / 缺 Python 或界面库 | Use CPython 3.13 with pip and venv. Install Tk for the panel or use a private terminal. 可用已有 uv 启动，见[部署手册](DEPLOY.md)。 |
| Dependency install failed / 依赖安装失败 | Check PyPI connectivity, platform wheels and pip. Recreate the project environment in a clean clone. Keep dependency hashes enabled. 检查网络和架构，不要跳过哈希验证。 |
| Missing fields / 缺配置 | Run `--configure` on the host. An environment field, even if empty, overrides saved data. 检查变量是否由实际运行进程继承。 |
| DeepSeek check failed / 模型检查失败 | Confirm the key, host network and exact model name. Review [DeepSeek errors](https://api-docs.deepseek.com/quick_start/error_codes/). 401 检查密钥，402 检查余额，429 降低频率。 |
| Out of credit or key refused / 余额不足或密钥被拒 | Top up or save a working key at the provider. After a top-up no restart is needed. A new key needs `--stop`, `--configure`, `--start`. The app looks at the balance about every 15 minutes, which is free. Koko sends the server owner one DM per outage, and a member who calls a buddy gets one short line. 余额约每 15 分钟查一次，不花钱。每次中断只私信群主一次，有人叫伙伴时会简短说明。充值后不用重启，换密钥要停机重配。不要替用户充值。 |
| Invite needed / 需要邀请 | Verify server ID, use the generated invite on the owner’s device, then check status. 确认加入的是目标服务器。 |
| Invalid token / 令牌错误 | Match each token to the Bot page. Confirm it is current, distinct and complete. 核对角色与令牌，必要时由持有人换新。 |
| Only @ and DMs work / 只能 @ 或私聊 | Enable Message Content Intent, save and restart. 开启并保存消息内容权限后重启。 |
| Name call ignored / 喊名字没回复 | Try an explicit @ in a writable test channel. Check permissions, cooldowns, Message Content and whether routing treated it as an indirect reference. 短回应和第三人称提及可能被判断为无需回复。 |
| Bots ignore a member / 机器人不理某位成员 | With a roles channel, members are invisible until they pick **AI Buddies can see me** in **Edit my roles**. 配置了身份组频道时，成员要先选可见。 |
| Nobody gets answers after an update / 更新后谁都没回复 | Expected once with an existing roles channel, because everyone starts invisible. If nobody can opt in, check the two visibility roles in [server setup](SERVER.md). 更新后默认隐形，请通知群友选择。 |
| No join survey / 没入群问卷 | Check Koko’s Server Members Intent, role setup, channel access and recipient DM settings. 确认成员允许接收私信。 |
| Badges pending / 身份组未就绪 | See [server setup](SERVER.md). Check hierarchy, same-name roles, existing grants and channel overrides. 核对权限和层级，勿扩大到管理员。 |
| Duplicate instance / 已有实例 | Use the same `BUDDIES_HOME` for `--status` and `--stop`. Stop the old instance before switching modes. 不要终止其他 Python 进程。 |
| No heartbeat / 无心跳 | Wait through startup, then retry `--status`. Check the chosen data directory, disk and owner permissions. Do not delete a runtime lock to bypass it. |
| Laptop asleep / 电脑休眠 | Local bots need a running host and network. Move to an authorized always-on host if requested, using its own credentials and private state. |

## Update and roll back · 更新与回退

1. Confirm a clean checkout with `git status --short`. Record `git rev-parse HEAD` privately. If there are local changes, preserve them. Avoid resetting the worktree.
2. Review incoming changes, coordinate a stop and check the data backup policy. Keep private backups outside Git. Use `python deploy.py --stop` and verify the stopped state.
3. For a clean clone tracking the intended release branch, run `git pull --ff-only` and `python deploy.py --agent`. Verify `--status` and the approved test channel. No automatic upgrade occurs.
4. If the update fails, stop that instance and use `git worktree add --detach ../buddies-rollback PREVIOUS_COMMIT` with the recorded commit. Verify data compatibility before starting the older version. Do not run both versions with the same tokens.

更新前确认工作区干净，记录旧版本和数据备份位置。先停机，再快进更新并复跑测试。如果新版失败，在单独目录检出已知可用版本，确认配置与数据格式兼容后再启动。不能擅自覆盖用户更改、删除档案或让两套实例争用同一套令牌。
