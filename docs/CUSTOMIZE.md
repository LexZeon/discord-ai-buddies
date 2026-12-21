# Make it yours · 改成你自己的角色

[Agent index](../AGENTS.md) · [Playbook](PLAYBOOK.md) · [Operations](OPERATIONS.md)

Change one thing at a time in your own clone or fork. Run `python deploy.py --check` after every change, then stop and start the installation. The tests describe expected behavior. Update a test only when you changed that behavior on purpose.

一次只改一处，改完先跑 `--check` 再重启。测试描述的是预期行为，只有你有意改变行为时才改测试。

## Easy · 改文字

| What | Where | Notes |
| --- | --- | --- |
| Personality | `app/cast.py`: `VOICES` (Chinese), `EN_VOICES` (English) | Same order as the names. Edit both languages. |
| Shared rules | `app/cast.py`: `COMMON` | Keep the honesty and privacy lines. |
| Emoji habits | `app/cast.py`: `EMOJI_STYLES` | |
| How the characters describe each other | `app/buddies.py`: `ROSTER` | Update it when a personality changes. |
| Join greetings | `app/greetings.py`: `LINES` | Keep `{who}` in every line. No API use. |
| Welcome DM and form text | `app/welcome.py`: `CHAT_GUIDE`, `CONSENT_QUESTION`, `SIGHT_QUESTION` | Describe what really happens with data. |
| News sources | `app/news.py`: `_FEEDS` | RSS only. Articles must be on the same host as the feed. Test with `Koko brief`. |
| Avatar | Developer Portal → **Bot** | The PNG files in `assets` are for the panel and for uploading. |

## Numbers · 改数值

| What | Now | Where |
| --- | --- | --- |
| Nearby posts and time window | 20 posts, 30 minutes | `app/nearby.py`: `LIMIT`, `SECONDS` |
| Posts that can still belong to one thought | 3 minutes apart | `app/nearby.py`: `PAUSE` |
| Follow-up without calling a name | 3 minutes | `app/followup.py`, and the matching 180 seconds in `app/service.py` |
| Quiet time before a one-minute reply | 60 seconds | `app/unanswered.py`: `delay` |
| Profile note | 1,000 UTF-8 bytes | `app/profiles.py`: `LIMIT` |
| Time between chats per member | 1.5 seconds | `app/brain.py`: `COOLDOWN` |
| Digest hour | 8 AM Pacific | `app/morning.py`, `app/brain.py`: `PACIFIC` |
| Model | `deepseek-flash` | `DEEPSEEK_MODEL` variable, no code change |

Members are told several of these numbers. Search for the old value in `app/welcome.py`, `app/service.py`, `README.md` and `docs`, and change the text together with the behavior. More nearby posts mean more of other people’s messages sent to DeepSeek, slower replies and higher cost.

改数值时，把告诉成员的说明一起改掉。附近消息调大，会有更多别人的发言发给 DeepSeek，回复更慢，花费也更高。

## Badges · 改身份组

Names are in `app/welcome.py`: `AFFILIATION`, `INTERESTS`, `GOALS`, `STANCE`. Colors are in `COLORS`. The reaction emojis are in `app/reaction_roles.py`: `ICONS`. Each list has matching emojis or colors, so keep the counts equal. Koko saves role IDs. After you change names on a running installation, old roles stay in Discord for the owner to review.

## Rename a character · 换角色名

This is a larger change, because names are also used to understand who is being called. Many files contain them, including the name patterns, setup fields and tests. Changing only the Discord display name does not teach the app a new name.

1. List every use: `git grep -n -i -E "koko|大肥鱼" -- app tests`.
2. Change `NAMES` and `EN` in `app/cast.py`, then every match in `app`. Pick a name that is not a common word, or it will be triggered by accident.
3. Koko also runs commands such as `Koko roles`. Rename those commands in the texts as well.
4. Leave the setup field names (`KOKO_TOKEN` and the others) alone. Saved configurations depend on them.
5. Update the tests to the new name and run `--check`.

Six slots are built in. Running fewer needs no code change, because empty slots stay offline. A seventh needs changes to the setup fields, status, tests and form.

程序靠名字判断在叫谁，所以换名字要改很多文件。只改 Discord 里的显示名，程序不认识新名字。配置项 `KOKO_TOKEN` 等不要改。少用几个角色不用改代码，留空即可。

## Keep these · 不要去掉

- One server per installation, and only current members in DMs.
- The visibility check before anything else reads a message.
- Encrypted credentials, the secret filter and generic error messages.
- One answer per message and at most one invited buddy, which prevents loops between bots.
- The license and the origin of the project in public copies.
