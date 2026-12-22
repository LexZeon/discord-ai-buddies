# Server setup · 服务器功能与边界

[Agent index](../AGENTS.md) · [Discord permissions](DISCORD.md) · [Verification](OPERATIONS.md)

## Start quietly · 从最小范围开始

Give the bots access to a dedicated test channel first. Restrict channel access with Discord permissions. The optional auto-reply channel field only controls the one-minute feature. Bots can still answer direct messages and be called in other accessible channels of the configured guild.

先只给机器人开放测试频道，在验证后再由管理员决定扩大范围。自动接话频道一栏只控制一分钟救场的默认频道。若只允许在特定频道使用，必须在 Discord 内限制机器人查看和发言的权限。仅更改自动接话设置无法限制点名、@ 或私聊。

| Optional setting | What happens when enabled | Required scope |
| --- | --- | --- |
| Welcome channel / 欢迎频道 | One online buddy may greet each new human account once it can talk. Greetings use local templates. | Koko, Server Members Intent and a text channel where bots can speak. |
| Roles channel / 身份组频道 | Koko prepares up to 18 badges, two visibility roles, one button panel and reaction boards on connection. Eligible new members can receive a private skippable survey. Members are invisible to the bots until they opt in. 成员默认对机器人隐形。 | Koko, Manage Roles, Add Reactions, Embed Links, read history and send permissions. |
| Auto-reply channel / 一分钟接话 | An eligible unanswered message may be processed after 60 seconds. One buddy can tag the author. | Message Content and an ordinary writable text channel. |
| Digest / 早报 | Koko publishes one brief at 8 AM Pacific during the 8 o’clock hour when online. | Owner command in an ordinary server text channel where Koko can post. |

IDs are entered in local setup. Leaving all three channel fields empty on a **new** installation avoids these extra features. A previously saved `auto` policy or news schedule persists across restarts. Disable it using the owner commands below. Removing an ID does not remove roles or messages already published in Discord.

## Owner commands · 仅群主操作

Send these as plain text to Koko in the intended server text channel after getting the owner’s approval. These are chat commands, not slash commands. With a roles channel, the owner is invisible too until they pick **AI Buddies can see me**, and the bots skip these commands until then. `Koko setup roles` also works by DM.

配置身份组频道后，群主自己也要先选可见，这些命令才有反应。`Koko setup roles` 可以私信发送。

| Command | Action / 效果 |
| --- | --- |
| `Koko auto status` | Check the channel and public default · 查看当前频道和全局默认设置 |
| `Koko auto on` / `Koko auto off` | Enable or exclude this channel · 开启或排除当前频道 |
| `Koko auto all` | Enable writable public text channels except explicit exclusions and roles · 扩大到公开可发言文字频道 |
| `Koko auto reset` | Reset to the configured auto channel, or none if empty · 恢复配置的默认频道，未填则全部关闭 |
| `Koko morning on` / `Koko 开启早报` | Enable an English or Chinese digest here · 在当前频道开启英文或中文早报 |
| `Koko morning status` / `Koko 早报状态` | Check the schedule · 检查早报设置 |
| `Koko morning off` / `Koko 关闭早报` | Disable the daily post · 关闭自动发布 |
| `Koko setup roles` | Retry badge provisioning in the configured channel · 排除冲突后重新准备领牌区 |
| `Koko member log` | By DM only. The last ten people who joined or left · 只能私信，查看最近十位进出的成员 |

## Optional badges · 自愿身份组

- **Affiliation** is single choice. University Student and University Staff are self-reported labels. They carry no official verification or access. **Stance** is single choice among Pro-AI, Neutral, Undecided and Against AI. **Interests and goals** accept multiple selections.
- Use **Edit my roles** to change choices. Survey answers are optional. Skipping leaves access unchanged. Profile consent is separate and grants no public badge.
- Create a dedicated text channel. Deny ordinary members Send Messages, thread creation and Send Messages in Threads there. Keep View Channel and Read Message History. Allow reactions for the desired workflow. Explicitly allow Koko to send and maintain the picker.
- Place Koko’s managed bot role above intended badges. The code rejects roles with privileges, channel-specific overrides or unsafe hierarchy. Same-name roles are skipped. Review conflicts manually. Do not delete or rename existing staff roles to force a match.
- For a separate buddy group at the top of the member list, create an unprivileged role such as **🤖 AI Buddies**, enable separate display and assign it only to the desired bots. Keep moderation roles above it. This is an optional manual Discord setting.

中文操作提示

1. 身份与立场各自单选，兴趣和目标多选。校内身份是自愿自报，不提供任何管理权限。可以全部跳过。个人档案需要单独同意。
2. 领牌频道建议只读。普通成员能看历史、点按钮和已有表情，不能发言、创建子区或在子区发言。单独允许 Koko 发消息、加反应并管理符合条件的身份组。
3. 把 Koko 的机器人身份组移到自选身份组上方。若遇到同名或已有权限的身份组，先请管理员检查冲突，再由服务器所有者决定是否执行 `Koko setup roles`。不要通过扩大权限或删除其他身份组排错。
4. 想单独展示机器人，可手动新建不带额外权限的 **🤖 AI Buddies**，打开“在成员列表中单独显示”，仅分给机器人。保留管理角色层级。

## Visibility · 谁能被机器人看到

- A roles channel turns on opt-in visibility. **Visible to AI Buddies** lets the bots read, answer and quote a member. **Invisible to AI Buddies**, neither role or both roles mean invisible. Without a roles channel, everyone is visible.
- If Koko can’t create these two roles, nobody can opt in and the bots stay silent in server chat. The desktop panel then shows “Check visibility roles” and `--status` asks you to check the roles channel. Resolve same-name roles, position and channel overrides, then send `Koko setup roles` by DM.
- Koko finds the roles by ID, so you can rename them. Installations from before this version keep their old names, **Visible to AI Bots** and **Invisible to AI Bots**, until you do. Never give them permissions.
- To ask newcomers before they can talk, add Discord’s own question. See [One question at the door](ONBOARDING.md).
- Tell members before you add a roles channel to a running installation. Everyone starts invisible.

配置身份组频道就会开启“自愿可见”。只有 **Visible to AI Buddies** 表示可见，另一个身份组、两个都没有或两个都有都算隐形。没有身份组频道时所有人可见。如果 Koko 建不了这两个身份组，就没人能选择可见，机器人在群里会保持安静：先处理同名身份组、层级和频道单独权限，再私信 Koko `setup roles`。身份组按编号识别，可以改名，但不要给它们任何权限。在运行中的部署上新增身份组频道之前，请先告诉群友。

## Member controls · 成员可用指令

| In chat or DM | Behavior |
| --- | --- |
| `Koko help` | Show usage and privacy information · 查看玩法与隐私提示 |
| `Koko brief` | Request a news brief now · 即时简报 |
| `Koko roles` | Request the optional private picker with badges, visibility and memory · 私信问卷，可改身份、可见和记忆 |
| `stop` | End the active follow-up window · 结束连续追问 |
| `forget` | Clear recent conversation memory separately from the profile · 清除短期对话记忆 |
| `profile` / `profile on` | Inspect or enable a profile · 查看或开启个人档案 |
| `profile set …` / `profile add …` | Replace or append a short note · 替换或追加 |
| `profile off` / `profile delete` | Pause use or erase and disable · 暂停使用或删除并关闭 |

Use DMs for profile commands. Every opted-in member shares one note across their buddies. The note is capped at 1,000 UTF-8 bytes. A public chat initiated by that member can update it. Automatic extraction excludes private messages. A DM can use the note after checking server membership. Calling the bots may cost the host money.

## Suggested member notice · 可由管理员审核的入群说明

> These buddies run on DeepSeek. Calling a bot, following up, or mentioning its name can send text to the model. Replies can use up to 20 nearby public posts from the last 30 minutes, including display names and timing. If this server has a roles channel, the bots can’t see you until you pick **AI Buddies can see me** there. In enabled channels, a quiet minute may also invite a reply. Keep secrets out of chat. DM a bot `profile` to see your optional memory settings.

> 这里的伙伴使用 DeepSeek。点名、追问、提到角色名或已开启的一分钟救场，都可能让模型处理消息。回复最多使用同一公开频道 30 分钟内的 20 条附近发言，可能包含显示名和时间。如果本服务器有身份组频道，在那里选择 **AI Buddies can see me** 之前，机器人看不到你。不要发送秘密信息。私信伙伴 `profile` 可以查看自愿开启的记忆设置。

Review and share this notice before rollout. The deployment command never posts this template on the operator’s behalf.
