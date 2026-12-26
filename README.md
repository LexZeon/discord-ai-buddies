# Discord AI Buddies

[简体中文](README.zh-CN.md) · [Agent deployment guide](AGENTS.md) · [MIT license](LICENSE)

Six characters for one Discord server. Ask Zeno to explain a paper, let Niko narrate a demo, or get Yuki to call in a second opinion. Each buddy can speak through a separate Discord bot account.

<table>
<tr>
<td align="center"><img src="assets/avatar.png" width="104" alt="Koko wearing a blue whale hat"><br><b>Koko</b><br>Delighted by everything</td>
<td align="center"><img src="assets/otter.png" width="104" alt="Rika with otter ears and goggles"><br><b>Rika</b><br>Saved you a seat. Denies it.</td>
<td align="center"><img src="assets/owl.png" width="104" alt="Mimi with an owl hood"><br><b>Mimi</b><br>Shy, notices everything</td>
<td align="center"><img src="assets/lynx.png" width="104" alt="Zeno with snow-blue hair"><br><b>Zeno</b><br>Quiet, secretly a softie</td>
<td align="center"><img src="assets/sun.png" width="104" alt="Niko with golden hair"><br><b>Niko</b><br>Instant sports commentary</td>
<td align="center"><img src="assets/cat.png" width="104" alt="Yuki with black and pink cat ears"><br><b>Yuki</b><br>Teases you, shares their candy</td>
</tr>
</table>

## Give your agent one sentence

> Deploy https://github.com/LexZeon/discord-ai-buddies on this machine following AGENTS.md, let me enter missing credentials only in the local masked setup, then start the bots and verify each account is online.

> 请按 https://github.com/LexZeon/discord-ai-buddies 的 AGENTS.md 在本机用中文界面部署，缺密钥只弹本机遮挡窗口让我填，启动后逐个确认上线。

You bring a server ID, your own [DeepSeek key](https://platform.deepseek.com/api_keys) and at least one [Discord bot token](https://discord.com/developers/applications). Start with Koko if you only have one. The operator pays for their own model calls. The bots run on the machine you choose and go offline when it sleeps. A spare Windows PC can [keep them online](docs/HOSTING.md).

## Run it yourself

Use CPython 3.11–3.14 with pip and venv. Python 3.13 is recommended. On Windows, double-click **Start AI Buddies.cmd** in a clone or extracted source ZIP to open the bilingual panel. On macOS or Linux use `python3` in place of `python`.

```sh
git clone https://github.com/LexZeon/discord-ai-buddies.git
cd discord-ai-buddies
python deploy.py --check
python deploy.py --start
python deploy.py --status
```

The launcher installs hash-locked wheels in `.venv`. On first launch, missing credentials open a local masked form if Tk and a display are available. In an interactive terminal, use `--terminal` for hidden credential input. When entering credentials on a remote host, use its own secret manager. The launcher does not load dotfiles.

| Command | Purpose |
| --- | --- |
| `python deploy.py --agent` | Check, configure, start and verify in one command. Reuses an active instance. |
| `python deploy.py` | Start in the background and check each account. Same as `--start`. |
| `python deploy.py --desktop` | Run from the desktop panel. Switch between English and 中文. Closing it disconnects the bots. |
| `python deploy.py --configure` | Edit local credentials and optional channels while stopped. |
| `python deploy.py --doctor` | Check configuration format offline. |
| `python deploy.py --status` | Check the current process, model preflight and Discord connections. |
| `python deploy.py --stop` | Ask this instance to shut down cleanly. |
| `python deploy.py --server install` | Move the buddies to a Windows PC that stays on, here or over SSH. See [Keep it running](docs/HOSTING.md). |
| `python deploy.py --serve --no-input` | Run in the foreground under a process manager. |
| `python deploy.py --check` | Install dependencies and run tests without Discord or DeepSeek accounts. |
| `python deploy.py --test-ui` | Open and close both UI languages with no live credentials. Requires Tk and a display. |

Use `--lang en` or `--lang zh` for operator messages. Switches in the desktop UI are remembered locally. To change modes, stop the current instance first. Only `--server install` adds an automatic start. No other command does.

## Discord setup

1. Copy your server ID using [Discord Developer Mode](https://support.discord.com/hc/en-us/articles/206346498-Where-can-I-find-my-User-Server-Message-ID). Create a bot in the [Developer Portal](https://discord.com/developers/applications) using [Discord’s setup guide](https://docs.discord.com/developers/quick-start/getting-started). Use the bot token, never a user token or OAuth client secret.
2. Under **Bot → Privileged Gateway Intents**, enable **Message Content Intent** for name calls, conversation and follow-ups. For Koko’s optional join survey or join greetings, enable **Server Members Intent** as well. Presence is unused. See [Discord’s Gateway documentation](https://docs.discord.com/developers/events/gateway#privileged-intents).
3. Select a server installation and invite each account to that same server. The launcher can show a server-specific invite if a token works but the account has not joined. Grant View Channels, Send Messages, Read Message History and Send Messages in Threads in the intended channels. Keep private spaces outside bot access. The optional roles feature additionally needs Manage Roles, Add Reactions and Embed Links for Koko. Place Koko above the badges. Administrator is unnecessary.
4. Enter your server ID, a [DeepSeek API key](https://platform.deepseek.com/api_keys) and each bot token locally. With only Koko connected, Koko can label replies for missing characters. Independent avatars, handoffs and accounts need their own tokens. Use the six PNGs in [assets](assets) when configuring the apps.
5. In an approved test channel, try `Koko, give me a tiny project idea!`, then `Can I finish it this weekend?`. A successful model-list check verifies access to the model name. A generated chat reply also tests billing and channel permissions.

## How chat works

- Say a name, @mention a bot, use Discord Reply in public text chat (even with the ping off), or DM a bot as a current member. A name appearing in conversation may be sent to DeepSeek to decide if someone was addressed.
- Follow up for three minutes without repeating the name. Say `stop` to end the conversation. A short reaction can get silence, an emoji or a sentence.
- Try `Rika, pass the mic to the shy owl` in a public text channel. Rika can mention Mimi, who replies once under the invitation. If a buddy just listed several names, `@ them out` picks **one** available guest from that list. Guests cannot start a chain. Another member posting in between does not cancel a guest reply or give the guest control of that member’s conversation.
- Chat follows the member’s language. Discord system notices are in English. The desktop panel’s local chat preview uses DeepSeek and stays out of Discord.
- A typed `@who` or `@ who` can describe a teammate. Try `Mimi, @who likes to say bloop?` with no Discord autocomplete. For two parts, try `Rika, give one reason to build a bike lane, then invite Zeno to challenge it.` The invitation tells the guest which part to answer.
- An idea written over several posts in a row gets one answer to the whole idea. In a DM, messages sent while a bot is still replying are answered together.
- Memory starts off. DM `profile on` to opt in, `profile` to inspect, `profile add …` or `profile set …` to edit, `profile off` to pause and `profile delete` to erase and disable. `forget` clears recent conversation for that member separately.
- Owners can use `Koko auto on` in one public channel, `Koko auto off`, `Koko auto status`, `Koko auto all` or `Koko auto reset`. With this enabled, one buddy may tag the author after 60 seconds of silence. `Koko morning on` selects a channel for an English AI digest at 8 AM Pacific while online. `Koko 开启早报` selects Chinese. `Koko morning off` disables it. `Koko brief` requests one now.

## Who the bots can see

With a roles channel, the bots can’t see a member until that member opts in. Koko creates two roles without permissions, **Visible to AI Buddies** and **Invisible to AI Buddies**. Neither role, or both, means invisible.

- An invisible member’s post is dropped when it arrives. It gets no reply, is not sent to DeepSeek and is not used as context for someone else. The program still receives it from Discord and checks it on the host for a bot’s name, only to show the question below.
- Members switch in the private **Edit my roles** form: pick **AI Buddies can see me** or **AI Buddies can’t see me** in the yellow box, then **Save**. Turning it off works at once and forgets the recent chat.
- The first time an undecided member calls a bot, Koko asks with two buttons in a DM. With closed DMs, Koko asks in the channel and removes that message after 60 seconds. Each member is asked once.
- The characters know that some members are invisible, never who. Where an invisible member spoke nearby, DeepSeek gets one empty marker without a name, text or time.
- By DM, an invisible member can still use `Koko roles`, `profile`, `profile off` and `profile delete`.
- Optionally, Discord itself can ask newcomers this one question before they can talk. See [One question at the door](docs/ONBOARDING.md).

Without a roles channel there is nowhere to choose, so every member stays visible. **Updating an installation that already has a roles channel?** Everyone starts invisible after the update. Tell your members first.

## Headless configuration

Use the local form or inject environment variables through your deployment platform. Variables override saved fields, including an explicit empty value. Use the same data directory for all commands. Never put actual credentials in Git, a prompt or command arguments.

| Variable | Effect |
| --- | --- |
| `BUDDIES_GUILD_ID` | Required. One numeric Discord server ID. Other servers cannot use this deployment. |
| `BUDDIES_DEEPSEEK_API_KEY` | Required. Used for this installation’s model requests. |
| `BUDDIES_KOKO_TOKEN`, `BUDDIES_RIKA_TOKEN`, `BUDDIES_MIMI_TOKEN`, `BUDDIES_ZENO_TOKEN`, `BUDDIES_NIKO_TOKEN`, `BUDDIES_YUKI_TOKEN` | At least one. One distinct bot token per account. |
| `BUDDIES_GENERAL_CHANNEL_ID` | Optional. Allow a random connected buddy to welcome newcomers. Requires Koko. |
| `BUDDIES_ROLES_CHANNEL_ID` | Optional. Allow Koko to create up to 18 self-selected, zero-permission badges and post a picker and reaction boards. Use a dedicated channel. This also turns on [opt-in visibility](#who-the-bots-can-see): members stay invisible to the bots until they choose otherwise. |
| `BUDDIES_TEST_CHANNEL_ID` | Optional. Enable one-minute replies here by default. This is also the reset target. |
| `BUDDIES_LANG` | Optional. `en` or `zh`. |
| `BUDDIES_HOME` | Optional private directory outside Git. Default is `%LOCALAPPDATA%\DiscordAIBuddies` on Windows or `~/.local/share/DiscordAIBuddies` elsewhere. |
| `DEEPSEEK_MODEL` | Optional. Defaults to [deepseek-flash](https://api-docs.deepseek.com/quick_start/pricing/). Choose a model supporting tools and JSON output. |

Optional channels and daily publishing start disabled. Assign the roles channel only after reviewing the badges in [app/welcome.py](app/welcome.py). Keep that channel read-only for members. Existing roles with the same names are skipped for safety. If setup needs repair, the server owner can DM Koko `setup roles` after resolving the conflict.

## Member privacy and costs

Tell members before granting the bots access. DeepSeek may receive a triggering message, recent turns, safe display names, timestamps, reply relationships and up to 20 nearby messages within 30 minutes in the same public text channel. This includes other people's posts. With a roles channel, only members who chose to be visible are included. Attachments and the configured roles channel are excluded from nearby context. `no reply` skips plain-name and automatic checks and excludes the message from nearby context. Never post secrets.

Each opted-in member has one shared profile of up to 1,000 UTF-8 bytes. Only the triggering member’s note is provided to the model. What they tell a buddy can update it automatically, in public chat and in DMs, so something said in a DM can shape a public reply. What they say to other people is never added. Yuki’s nickname opt-out is separate.

Small things count, including a new snack, a game or a first attempt at pottery. A clear preference is kept directly once the reply is posted. For anything else the app then asks the model one short question: which of the member’s own clauses are about them. This is a second small model call per message of an opted-in member. The app removes private topics, other people and “don’t save this” first, and stores the original wording, with a short subject when an answer like “hades” needs one. Older entries can roll off when the note fills up. Add `don’t save this` to a message to skip its automatic profile update. This does not prevent the chat itself from being processed.

Windows protects saved tokens and profile contents with DPAPI. On macOS and Linux the local encryption key lives beside the data in an owner-only directory. Protect that directory and its backups. It also contains IDs, role mappings, nickname opt-outs, channel choices, status and, with a welcome or roles channel, the times members joined and left. The server owner can DM Koko `member log` to see the last ten. Conversation history is in process memory. Discord and DeepSeek have their own data policies.

Routing, replies and follow-ups can each use API calls. Built-in cooldowns and per-process limits do not impose a spending cap. Restrict bot visibility to intended channels, start small and monitor [DeepSeek usage and pricing](https://api-docs.deepseek.com/quick_start/pricing/). If the account runs out of credit, the server owner gets one DM and `--status` says so.

## License

The code, documentation and six original avatar PNGs are available under the [MIT License](LICENSE). Copyright © 2026 LexZeon.
