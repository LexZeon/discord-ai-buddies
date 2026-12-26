# Agent playbook · 从空机器到交接

[Agent index](../AGENTS.md) · [Deployment](DEPLOY.md) · [Hosting](HOSTING.md) · [Onboarding](ONBOARDING.md) · [Customize](CUSTOMIZE.md)

This is the long version of [AGENTS.md](../AGENTS.md) for an agent that carries a deployment from start to finish. Every step says who acts, what to run, what success looks like and what to do otherwise. You can stop after any step and resume later. Nothing here needs a value from the project author.

给部署 agent 的完整流程。每一步都写明谁来做、运行什么、怎样算成功、不成功怎么办。随时可以停下，下次从“接着做”一节继续。

## 1. Ask once · 一次问清

Send the operator one message with these questions. Use the default when they have no preference. Never ask for a key or token in chat.

| Question | Default | Why it matters |
| --- | --- | --- |
| Which computer or server should run the buddies? | This one | They are online only while that host is awake and connected. |
| Which Discord server, and are you its owner or an administrator? | None. Required | Only someone who can add apps can authorize the invites. |
| How many characters now? | Koko alone, others later | Each online avatar needs its own Discord application. |
| Do you already have a DeepSeek API key with credit? | Create one | Chat costs the operator money. |
| May members choose whether the buddies see them? | Yes, for a server with other people | This needs a roles channel. Everyone starts invisible. |
| Any of these: join greeting, one-minute replies, daily digest? | None | Each one posts without being asked. |
| Should it start again after a reboot? | No | This adds a startup entry to the host. See [Hosting](HOSTING.md). |
| May I send test messages, and in which channel? | No | Test posts are visible to members. |

中文版可以直接发给部署者：

> 部署前需要你定几件事，没想法就按括号里的来：放在哪台电脑上跑（就这台）；哪个 Discord 服务器，你是不是服主或管理员（必答）；先上几个角色（先上 Koko）；有没有已充值的 DeepSeek API 密钥（没有就新建）；要不要让成员自己选择是否被 AI 看到（服务器里有别人就建议要）；要不要入群欢迎、一分钟接话、每日早报（都先不要）；电脑重启后要不要自动启动（先不要）；我能不能在某个频道发测试消息（先不发）。密钥和令牌不要发给我，一会儿在本机窗口里填。

## 2. Who does what · 分工

| Agent | Operator only |
| --- | --- |
| Install, test, start, stop, read the status, explain results | Sign in to Discord and DeepSeek, solve captchas, accept terms |
| Say which page to open and which switch to turn on | Create applications, copy tokens and keys into the masked form |
| Show the invite link that `--status` prints | Check the server and permissions, then authorize |
| Propose optional features and explain their side effects | Approve them, pay for API use, tell the members |

Stop and ask before you post in Discord, change server settings, add a startup entry, spend money, reset a token or touch another running bot.

## 3. Prepare the host · 准备环境

Use `python` on Windows and `python3` on macOS or Linux.

| Run | Success | Otherwise |
| --- | --- | --- |
| `python --version` | 3.11 to 3.14 | Install CPython 3.13, or use uv as shown in [Deployment](DEPLOY.md). |
| `git --version` | Any version | Use the ZIP download in [GitHub](GITHUB.md). |
| `git clone https://github.com/LexZeon/discord-ai-buddies.git` | A new folder | If the folder exists, check `git status --short` and reuse it. Never overwrite local changes. |
| `python deploy.py --status` | Exit 3, “AI Buddies is stopped.” | Any other exit means an instance already uses this data directory. Go to step 6. |
| `python deploy.py --check` | Exit 0 and `OK` after the test count | Dependency errors: check PyPI access. Test failures: report them and stop. Do not start a bot. |

`--check` needs no credentials and never contacts Discord or DeepSeek. The first run downloads dependencies.

## 4. Discord and keys · 建应用、填密钥

1. Walk the operator through [Discord](DISCORD.md) for one application per character. Before you move on, confirm in words, not screenshots of tokens: **Message Content Intent** is on for every account, **Server Members Intent** is on for Koko if there is a welcome or roles channel.
2. Run `python deploy.py --configure --lang en` or `--lang zh`. A masked window opens on the host. On a machine without a display add `--terminal`. On a server without an interactive terminal, the operator sets the variables listed in [Credentials](CREDENTIALS.md).
3. Leave the three channel fields empty on the first run. Add them in step 7.
4. Run `python deploy.py --doctor --no-input`. Exit 0 lists the configured characters. Exit 2 prints the missing field names. The check is local and does not prove a key works.

第一次先把三个频道留空，确认能聊天之后再加功能。`--doctor` 只检查格式，不联网。

## 5. Start · 启动

Run `python deploy.py --start`. It waits up to about 65 seconds, then prints one line per character. Allow the command at least 90 seconds. It leaves one background process running after it returns.

If it prints `Startup failed`, run `python deploy.py --serve --no-input` in the foreground to see the reason, fix it, stop that process with Ctrl+C and start again.

## 6. Read the status · 看懂状态

`python deploy.py --status` is the only source of truth.

| Exit | Meaning | Next |
| --- | --- | --- |
| 0 | The model check passed and every configured account is connected | Step 7 or 8 |
| 1 | Running, but something below is incomplete | Use the next table |
| 2 | Configuration or environment problem | Read the printed line, run `--doctor` |
| 3 | Stopped | Step 5 |

| Line contains | Cause | Fix |
| --- | --- | --- |
| `online` | Connected to the right server | Nothing |
| `online with @ and DMs only` | Message Content Intent is off | Operator turns it on in the developer portal, then stop and start |
| `join survey requires Server Members Intent` | The intent is off for Koko | Same page, then stop and start |
| `invite this bot and check status again` | The account is not in the server | Give the operator the link on the next line. Check again a minute after they authorize. If it doesn’t change, stop and start. |
| `check the bot token` | Wrong, old or swapped token | Operator pastes the current token of that application in `--configure` |
| `connection failed` | Discord refused or could not be reached | Check the network and the intents |
| `reconnecting` | A temporary drop. It retries by itself, waiting up to about a minute | Wait two minutes and check again. Do not restart in a loop. |
| `check roles channel and permissions` | Koko can’t prepare the badges or the visibility roles | See [Server setup](SERVER.md), then `Koko setup roles` by DM |
| `DeepSeek check failed` | Key, network or model name | See the error table in [Operations](OPERATIONS.md) |
| `out of credit` | The DeepSeek account is empty. The accounts stay online but nobody gets an answer | The operator tops up. Never do it for them. No restart needed. |
| `rejects the API key` | The key was deleted or replaced | Operator pastes a working key in `--configure` after a stop |
| `No recent heartbeat` | Still starting, or the process hangs | Wait 20 seconds. Never delete `runtime.lock`. |

Changing the configuration needs a stop. Run `--stop`, `--configure`, then `--start`. Tell the operator before a stop, because every character goes offline.

## 7. Turn on features one at a time · 逐个打开功能

After each change, run `--status` and tell the operator what members will notice.

1. **One channel first.** Limit the accounts to a test channel with Discord permissions until a real reply works.
2. **Roles channel.** Badges and opt-in visibility. Tell members first, because everyone becomes invisible until they choose. The operator has to choose too, or owner commands are ignored. Details in [Server setup](SERVER.md).
3. **One question at the door.** Discord asks newcomers about visibility before they can talk. Set up the roles channel first. Steps and side effects in [Onboarding](ONBOARDING.md).
4. **Welcome channel.** One buddy greets each newcomer in public.
5. **One-minute replies.** A quiet message can get an answer from a buddy, which costs API use.
6. **Daily digest.** The owner writes `Koko morning on` in the target channel.
7. **Start after a reboot.** See [Hosting](HOSTING.md).
8. **Your own characters.** See [Customize](CUSTOMIZE.md).

## 8. Prove it works · 验收

Follow the live test in [Operations](OPERATIONS.md), only in a channel the operator named. If they did not allow test posts, ask them to type `Koko, invent a two-word name for a moon bakery.` themselves. No answer? Check these in order: the member is visible, the account can see and write in that channel, the DeepSeek account has credit, `--status` still exits 0.

Report four facts separately: tests passed, accounts connected, a real reply arrived, a feature is only configured. The first two do not prove the third.

## 9. Pick up where you left off · 接着做

Run these three commands in the project folder. They change nothing on Discord.

| Run | It tells you |
| --- | --- |
| `git status --short` | Whether someone changed the source. Preserve those changes. |
| `python deploy.py --status` | Whether it runs. If it does, go to step 6 and do not start another copy. |
| `python deploy.py --doctor --no-input` | Whether configuration is complete. Exit 2 means go to step 4. |

If the operator used a custom `BUDDIES_HOME`, set the same value first. Otherwise these commands look at a different, empty installation.

中断后先跑这三条，看清楚再动手。用过自定义 `BUDDIES_HOME` 的，要先设成同一个值，否则看到的是另一份空的安装。

## 10. Hand over · 交接

Give the operator this summary. Leave out keys, IDs, names of members and chat text.

```text
Running on / 运行在        <this computer | server name>
Version / 版本             <short commit>
Characters / 角色          <online, limited or waiting for an invite>
Real chat / 真实对话        <worked in the approved channel | not tested>
Turned on / 已开启          <features, or none>
After a reboot / 重启后     <starts by itself | start it again>
Start / 启动               python deploy.py --start
Stop / 停止                python deploy.py --stop
Check / 查看               python deploy.py --status
Data folder / 数据目录      <default | custom BUDDIES_HOME>
Still open / 还没做         <operator actions, or none>
```

Also say in one sentence that closing the laptop lid or losing the network takes the buddies offline, and that DeepSeek bills the operator’s account.
