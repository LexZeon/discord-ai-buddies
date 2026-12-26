# Privacy and release checks · 隐私与发布检查

[Deployment](docs/DEPLOY.md) · [Local credential entry](docs/CREDENTIALS.md) · [Publication](docs/GITHUB.md)

## What belongs where · 数据边界

| Location | Contents |
| --- | --- |
| Public Git repository | Source, documentation, dependency hashes, fictional tests and six licensed avatars. The images retain their generation provenance. |
| Operator’s private data directory | Protected credentials, profile records and local settings. Operational files can include numeric IDs, role mappings, channel choices, nickname opt-outs, the IDs of members already asked about visibility and of recent visible posts, an invitation URL, digest scheduling, when the owner was last told about a DeepSeek outage and process status. |
| Process memory | Recent conversation history, routing state, temporary API credentials and caches. Idle conversation history expires after 30 minutes. The automatic follow-up window is three minutes. |
| Discord | Server messages, DMs, membership checks, role changes and bot account operations. |
| DeepSeek | Triggering messages, model routing checks, recent turns, public context and the triggering member’s enabled profile. News summaries can include public feed excerpts. |
| Public RSS providers | Feed requests for news features. These requests do not include a Discord chat prompt or model key. |

The service allows one configured Discord guild per deployment. A DM requires a fresh guild membership check. The configured roles channel, DMs and private-channel history are excluded from nearby public context. Public context can include up to 20 posts from the same public text channel over 30 minutes, including other people, display names and timestamps. With a roles channel, posts by members who did not opt in to visibility are dropped on arrival and never reach the model. An empty marker shows that something was left out. A failed role lookup counts as invisible. A public post may reach the model if a bot name is mentioned, even when the final decision is silence.

A user’s profile defaults to off. Only the triggering person’s enabled profile enters model context. Automatic updates use only what that person tells a buddy, in public channels and in DMs, so a DM can shape a public reply. For an opted-in member, a second small model request asks which of their own clauses are about them. The app first drops clauses that look private, such as health, contact details and credentials. That filter works on wording and can miss some. `profile off` pauses use, `profile delete` removes the note and disables it, and `forget` clears recent conversation state separately. Yuki’s personal nickname preference is maintained independently of the shared profile.

使用前请将[成员说明](docs/SERVER.md)告知群友。公开消息里的名字、短句和追问都可能进入语义判断，即使最终没有公开回复。开了档案的成员对伙伴说的话，公开和私聊都可能记进档案，也可能影响公开场合的回复。配置身份组频道后，没有选择可见的成员，消息一到就丢弃，不会发给模型。只在需要的频道授权，避免把机器人加入机密讨论区。任何模型都可能误判，不要把秘密、内部文档或敏感身份信息贴进聊天。

## Protect local state · 本机存储

- Windows uses the signed-in account’s [DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) to protect saved credentials and profile contents. On macOS and Linux, [Fernet](https://cryptography.io/en/latest/fernet/) uses a local key in the private data directory. Keep the directory owner-only (0700) and key owner-only (0600).
- `--server install` moves the credentials and profiles to another Windows PC over your SSH connection. There they are encrypted with that PC’s machine-level DPAPI, and the folder is open only to SYSTEM, administrators and the built-in LOCAL SERVICE account that runs the app. Any administrator of that PC can recover them. Use a PC whose owner you trust and tell members where their notes live.
- Anyone with effective access to the running user’s account, process or both the local key and its data can potentially recover sensitive information. Protect backups, OS accounts, process environments and recordings. Keep `BUDDIES_HOME` outside any checkout, synced folder or shared volume.
- With a welcome or roles channel, `member-log.json` records when members join, get past Discord’s join questions and leave. It holds account IDs and times only, includes members who are invisible to the bots and expires after 180 days. Only the server owner can read it, by DM. It never goes to the model. Tell members about it. To clear it, stop the app and delete the file.
- Never give an agent a live key in chat. Use the local masked form or a host-managed secret store. Never let a troubleshooting session capture developer-portal tokens, a profile, private message logs or a whole environment dump.

用 `--server install` 搬到另一台电脑后，密钥和档案按那台电脑加密，那台的管理员仍有能力解开，请选信得过的电脑，并告诉群友。

密钥和档案内容有本机加密保护，但状态文件、频道配置、成员进出记录和部分 ID 仍需通过操作系统权限保护。不要把配置目录、角色映射、群聊截图、消息导出、运行日志或开发用临时目录上传。加密文件和本机加密密钥也不应进入仓库。

## Before publishing · 提交前检查

Use a new clean export if prior history may contain private data. Review every intended file, including tests and examples. Stage explicit paths as in [the GitHub guide](docs/GITHUB.md). Use a GitHub no-reply author address if you want to avoid exposing a personal email.

```sh
git diff --cached --check
git diff --cached --stat
python -I -B tools/check_release.py --noreply
python deploy.py --check
```

After committing, repeat the check with `python -I -B tools/check_release.py --history --noreply`. It scans the index and reachable Git file versions for unexpected paths, token-like strings, long Discord identifiers, personal paths, email addresses and unexpected image metadata. It only reports categories and file names. It does not guarantee anonymization. Manually review commit messages, contextual references, filenames, media, examples and public attribution too. A release scanner cannot see private copies elsewhere.

先确认暂存区没有个人资料、服务器标识、真实群聊、邀请链接、可执行程序、运行时数据或个人邮箱。工具通过后还要人工检查提交说明、文件内容和图片。新加文件要先检查用途，再按需调整允许清单。不要为了通过扫描而直接关闭检查。

## If something escapes · 泄露处置

Revoke the exposed key at its provider promptly, update the local deployment and inspect provider activity. Preserve only the minimum evidence needed for investigation. Do not paste the affected value into a report. Follow [GitHub’s remediation guidance](https://docs.github.com/en/code-security/secret-scanning/working-with-secret-scanning-and-push-protection/remediating-a-leaked-secret) and [sensitive history cleanup guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository). Coordinate any destructive repository action with maintainers.

若发现泄露，优先在 Discord 或 DeepSeek 官方后台撤销或轮换受影响的凭据。随后复查用量和授权、替换部署配置并确认服务恢复。公开过的秘密必须按已泄露处理。仅删除最新版本里的文件无法清除历史和其他副本。不要在公开 Issue 中张贴泄露内容。
