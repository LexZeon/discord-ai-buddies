# GitHub · 获取项目、派生与发布

[Agent index](../AGENTS.md) · [Deployment](DEPLOY.md) · [Release checks](../SECURITY.md)

## A. Install a public copy · 只想用机器人

No GitHub credential is required to clone this public repository. Choose an empty parent directory.

```sh
git clone https://github.com/LexZeon/discord-ai-buddies.git
cd discord-ai-buddies
git rev-parse --short HEAD
python deploy.py --agent
```

没有 Git 时，在 [GitHub 项目主页](https://github.com/LexZeon/discord-ai-buddies) 选 **Code → Download ZIP**，完整解压。Windows 双击 **Start AI Buddies.cmd**，也可以在包含 `deploy.py` 的目录打开终端执行部署命令。不要直接在压缩包里运行。

If a checkout exists, check `git status --short` and the remote owner locally. Avoid dumping remote URLs into an agent transcript. URLs can contain credentials. Do not overwrite uncommitted work. Use a new directory when the existing checkout has a different purpose.

## B. Keep a copy on your own GitHub account · Fork

1. Sign in to the intended GitHub account. Open the [upstream project](https://github.com/LexZeon/discord-ai-buddies), click **Fork**, select the intended owner and choose **Create fork**. Review the [GitHub fork guide](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/fork-a-repo).
2. Clone the fork using its **Code → HTTPS** URL. Use a clean URL without a token. Check its owner before pushing. Add the original project as a read-only update source.

```sh
git remote add upstream https://github.com/LexZeon/discord-ai-buddies.git
git fetch upstream
git status --short
```

需要保存自己的修改时，可以 Fork 后从自己的账号克隆。`origin` 应指向自己的副本，`upstream` 指向原始仓库。公开派生仓库内的代码也公开。任何服务器配置、密钥、聊天记录和成员资料都要留在仓库外。仅仅换一个部署服务器或填写 API 无需修改源码和提交 Git。

## C. Publish a separate clean project · 独立发布

Use this route only when the owner explicitly requests publication. A clean copy avoids publishing local development history. Keep the MIT copyright notice and license with all copies.

1. **Start clean.** Export just the intended public source into a new folder. Do not copy an old `.git`, working directory, private data folder, logs, screenshots, binary builds, local environment, personal prompts or a credentials file. Inspect every selected file, including examples, tests and avatar metadata.
2. **Create the remote.** Open [github.com/new](https://github.com/new), verify the owner, choose an available name and review visibility. Select Public only with authorization. For a project already containing its own README and license, leave the initialization options empty. GitHub documents this in [Create a new repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository).
3. **Use a private commit email.** In [GitHub email settings](https://github.com/settings/emails) find the no-reply address associated with the publishing account. See [GitHub commit email](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address). Substitute the values below locally. Avoid global identity changes.
4. **Stage deliberately.** Only run the following example in the clean export, never inside the old clone or a parent directory. Add any additional intended files by exact name and review them individually.

```sh
git init -b main
git config --local user.name "YOUR_PUBLIC_HANDLE"
git config --local user.email "YOUR_GITHUB_NOREPLY_ADDRESS"
git add -- .gitignore .gitattributes LICENSE README.md README.zh-CN.md AGENTS.md SECURITY.md
git add -- deploy.py "Start AI Buddies.cmd" requirements.in requirements.txt
git add -- "app/*.py" "tests/*.py" "tools/*.py" "docs/*.md" "assets/*.png"
git diff --cached --check
git diff --cached --stat
python -I -B tools/check_release.py --noreply
python deploy.py --check
```

5. **Publish only after the checks pass.** Replace `YOUR_OWNER` and `YOUR_REPO` with the confirmed new target name. A fresh repository should have no remote commits. If the target is occupied, stop and reconcile ownership and history first. Use an existing GitHub credential manager or complete the normal GitHub browser sign-in. [GitHub credentials](https://docs.github.com/en/get-started/git-basics/caching-your-github-credentials-in-git) · [Pushing commits](https://docs.github.com/en/get-started/using-git/pushing-commits-to-a-remote-repository)

```sh
git remote add origin https://github.com/YOUR_OWNER/YOUR_REPO.git
git ls-remote --heads origin
git commit -m "Publish Discord AI Buddies"
python -I -B tools/check_release.py --history --noreply
git push -u origin main
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

6. **Verify the public result.** Match the commit IDs, inspect the README and license and perform a fresh anonymous clone. Run `python deploy.py --check` there with no live application credentials. The verification copy should never connect to production bots.

### 中文发布核对

- 在 GitHub 网页新建空仓库，核对所有者、可见性和仓库名。已有 README 和 MIT 文件时，不要让网页再初始化一套文件。
- 在新的干净目录里保留必要源码、六张授权头像、测试、说明和许可证。不要直接把开发工作区、桌面程序目录或配置目录整体上传。
- 只给这一个仓库设置公开昵称和 GitHub 提供的隐藏邮箱。按上面的明确清单暂存，先跑隐私检查和回归测试，再提交。提交后继续扫描历史。
- 推送只选自己的目标仓库。登录交给 Git Credential Manager 或浏览器。禁止把 GitHub Token 拼接到网址里。不要强制推送覆盖他人的历史。
- 独立改版如需 Agent 从新地址部署，请把首页和操作手册中的部署地址更新为新仓库，保留上游来源和 MIT 版权说明。GitHub 的 Secrets 也不会自动变成本机程序的环境变量。
- 推送后对照远端提交、浏览公开文件并重新克隆验证。若发现密钥曾进入公共历史，按[泄露处置流程](../SECURITY.md)立即轮换。单删文件不能消除历史副本。
