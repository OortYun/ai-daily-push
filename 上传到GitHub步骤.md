# 自己传到个人 GitHub 实现“不开电脑也能每天定时推送 + 手机一键复制口播”

我已经把全套文件都帮你准备并测通了（包括手机专属页面和每天早上 08:30 自动抓取推 Bark 的定时规则）。你只需要按下面 **4 步** 传到自己的 GitHub，以后电脑彻底关机也能天天准点收到：

---

## 第 1 步：在 GitHub 新建一个空白仓库
1. 登录你的 GitHub，点右上角 **「+」→「New repository」**。
2. 仓库名填 `ai-daily-push`（随便起英文名就行），权限选 **Public**（公开才能免费开启手机网页），点最下面绿色按钮 **Create repository**。

## 第 2 步：把电脑里这个文件夹传上去
把下面这个文件夹里的所有内容（**注意保留隐藏的 `.github` 文件夹**，里面是每天定时跑的规则）传到刚才新建的仓库：
`/Users/falaliwen/.gemini/antigravity/scratch/ai-daily-bark-pusher`

> 最简单传法：打开终端复制粘贴下面几行（把 `你的GitHub用户名` 换成你自己的用户名）：
> ```zsh
> cd /Users/falaliwen/.gemini/antigravity/scratch/ai-daily-bark-pusher
> git init -b main
> git add .
> git commit -m "初始化每日AI推送与手机口播页"
> git remote add origin https://github.com/你的GitHub用户名/ai-daily-push.git
> git push -u origin main
> ```

## 第 3 步：把你的 Bark 手机密钥存进隐私设置（防泄露）
1. 打开你的 GitHub 仓库，点顶部 **Settings** → 左侧 **Secrets and variables → Actions**。
2. 点绿色按钮 **New repository secret**：
   * **Name** 填：`BARK_KEY`
   * **Secret** 填：你苹果手机 Bark 首页那串专属密钥（不要写进公开代码里）
   * 点 **Add secret** 保存。

## 第 4 步：打开手机专属网页 + 点一次立即试推
1. **开启手机专属网页**：
   * 在仓库顶部点 **Settings** → 左侧 **Pages**；
   * **Branch** 选 `main`，后面的文件夹选 **`/docs`**，点 **Save**；
   * 等 1 分钟刷新页面，上面就会出现你的专属手机网址（形如 `https://你的用户名.github.io/ai-daily-push/`），在苹果手机 Safari 打开后点底部分享按钮 → **「添加到主屏幕」**，手机桌面就会多出一个像独立 App 一样的“每日AI口播”图标！
2. **立刻试推一次**：
   * 在仓库顶部点 **Actions** → 左侧点 **「每日定时抓取AI资讯并推到手机」** → 右边点 **Run workflow** 试跑一次。
   * 约 30 秒后你手机 Bark 就会弹出通知，点通知就能直接跳到你的手机页，点一下蓝色大按钮 **「一键复制口播提纲」**，去剪映提词器直接粘贴开拍！

---

### 以后想改每天的推送时间怎么办？
打开仓库里的 `.github/workflows/daily-ai-push.yml`，改这一行就行（GitHub 默认用世界标准时间，**北京时间减 8 小时**）：
* 每天早上 **08:30**（默认）：`'30 0 * * *'`
* 每天早上 **09:00**：`'0 1 * * *'`
* 每天晚上 **21:00**：`'0 13 * * *'`
