# One question at the door · 入群必答题

[Agent index](../AGENTS.md) · [Server setup](SERVER.md) · [Playbook](PLAYBOOK.md)

Discord can ask newcomers a question before they can talk. One question is enough here: may the AI Buddies see you? This page sets it up with Discord’s own **Onboarding**. It is optional. The app works the same without it, and Koko never changes this setting.

用 Discord 自带的“新成员引导”，在新人发言前只问一题：AI 伙伴能不能看到你。可选功能，不开也能正常使用。

## Is it a good fit · 适不适合

| Good for | Skip it when |
| --- | --- |
| A server with a roles channel, where members choose visibility | There is no roles channel. Everyone is visible, so there is nothing to ask. |
| Newcomers who never open a roles channel | A private server where everyone already knows the bots |

Ask only this one question. Each extra required question makes more people leave. Interests and badges stay optional in Koko’s form.

People who joined earlier keep the roles they have. As far as the author has seen, Discord does not make them answer. They can still switch with **Edit my roles**.

## What changes · 会改变什么

Onboarding needs a **Community** server. Turning Community on also changes these server settings. Show the list to the owner and get a clear yes first.

| Setting | After | Can it go back? |
| --- | --- | --- |
| Verification | Members without a role need a verified email address | Required while Community is on |
| Media filter | Scans images from every member | Required while Community is on |
| Default notifications | Only @mentions | Yes, in **Engagement** |
| @everyone role | Loses Mention @everyone, Create Expressions and Create Events | Yes, in **Roles**. Keep Mention @everyone off. |
| Rules and updates channels | Discord offers to create two channels | You may be able to choose none or pick existing ones |

The owner also accepts Discord’s community guidelines in that wizard. Let the owner do that step.

## Set it up · 设置步骤

First finish the roles channel in [Server setup](SERVER.md). Koko must have created **Visible to AI Buddies** and **Invisible to AI Buddies**. An installation from before this name may show **Visible to AI Bots**. That works too, and an administrator can rename the roles.

1. **Server Settings → Community Overview** or **Enable Community**. Follow the wizard.
2. **Server Settings → Onboarding**. Start the setup.
3. **Default Channels.** Select every public channel, so the answer never hides one. Discord asks for at least seven, and members must be able to write in at least five.
4. **Customization Questions → Pre-join Questions → Add a Question.** Use the text below.
5. Turn **Allow multiple answers** off and **Required** on. Discord starts with the opposite.
6. **Server Guide.** Skip it, or fill it in if the owner wants one.
7. **Review → Preview.** The finish button stays grey until an answer is picked. The preview can show older text until you reload it.
8. **Enable Onboarding.**

| Field | Text | Role |
| --- | --- | --- |
| Question | Can our AI Buddies (chat bots) see you? | |
| Answer 1 | **AI Buddies can see me** · Chat with them. DeepSeek processes your chats and recent public posts. | Visible to AI Buddies |
| Answer 2 | **AI Buddies can’t see me** · Nothing goes to DeepSeek. Every channel stays open to you. | Invisible to AI Buddies |

Keep the descriptions short. Discord cuts longer ones, and the end is usually the important part. Do not preselect an answer or describe one as better.

说明文字要短，太长会被截断。两个选项都写清楚后果，不要替新人预选，也不要暗示哪个更好。

## How Koko adapts · Koko 会怎么配合

The public greeting and Koko’s welcome DM wait until the newcomer has answered and can talk. Koko checks every few seconds at first, then less often, for up to a day. Someone who leaves at the question gets no welcome.

When a member joins, Koko reads the Onboarding settings. If a required pre-join question covers both roles, the welcome DM says “your answer when you joined” instead of calling the newcomer invisible. **Save** does not touch the two roles unless the member picks again. All other questions stay in the form.

If Onboarding is off, the question is optional, one role is missing or Discord doesn’t answer within five seconds, Koko uses the normal form. No extra permission is needed. Someone with both roles counts as invisible and gets asked again once.

新人答完、能发言之后，公开欢迎和 Koko 的私信才会发出。没答完就离开的人不会收到欢迎。群主可以私信 Koko `member log` 查看谁在这一步离开，见[群功能手册](SERVER.md)。

## Check and undo · 检查和撤销

1. Ask the owner to join with a second account, or to watch the next newcomer. Check that the answer gives the right role, that all public channels appear and that the welcome comes after the answer.
2. Call a buddy from an account that chose **AI Buddies can’t see me**. Nothing should happen.
3. To undo the question, turn Onboarding off. Existing roles stay.
4. To undo everything, turn off Community. Check notifications and the @everyone permissions afterwards.
