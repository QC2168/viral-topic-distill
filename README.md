# 爆款选题蒸馏

搜集 YouTube、TikTok、Reddit 上一个赛道的爆款、对标频道和热评，再根据这些数据出 10 个带依据的选题。

**在线使用：https://topic.aigce.com** ，填一个 Monid Key 就能用，不用装任何东西。

![工作台截图](docs/screenshot.png)

这个仓库里有两样东西：

| | 适合谁 | 怎么用 |
| --- | --- | --- |
| **网页版工作台** | 不用 Agent，想打开网页直接用 | 打开 https://topic.aigce.com ，或者按下面的方法自己部署 |
| **Agent skill** | 用 Claude Code 等 Agent | 装好后一句话跑完整套拆解，最后生成一份本地报告 |

两者用的都是 [Monid](https://monid.ai?fpr=lonely) 的数据接口。YouTube、TikTok、Reddit 免费，X、小红书、抖音按次付费。

---

## 一、网页版

### 1. 准备 Key

1. 注册 [Monid](https://monid.ai?fpr=lonely)
2. 打开 [API Keys 页面](https://app.monid.ai/access/api-keys)，新建一个 Key
3. 粘贴到网页左上角，点「查余额」，能显示余额就说明 Key 可以用

没有 Key 的话，可以先点右边的「先看示例结果」，看看跑出来是什么样子。示例是一次真实运行的数据（AI 视频赛道）。

### 2. 填写和运行

左边从上往下填：

1. **搜什么**（免费）：赛道关键词、YouTube 对标频道、Reddit 社区，再写一句自己的定位，出选题时会参考
2. **付费对标**（可不填）：X 账号、小红书关键词、抖音关键词
3. 底部会显示这次免费调用几次、付费调用几次、最多花多少钱，确认后点「开始搜集」
4. 等一两分钟，右边会出来各平台的结果。点「出选题」生成 10 个选题，可以复制成 Markdown 或下载全部数据

### 3. 花费

| 内容 | 价格 |
| --- | --- |
| YouTube、TikTok、Reddit 搜索、频道、字幕、评论 | 免费 |
| X，每个账号最近 50 条原创推文 | $0.00025 |
| 小红书，每个关键词 20 条笔记 | 约 $0.01 |
| 抖音，每个关键词按点赞排序的一页视频（约 15 到 20 条，不返回播放量） | $0.01 |
| 出选题（调用 Monid 上的 Gemini 接口） | 一次约 $0.001。主接口出错会自动换备用接口，最多约 $0.005 |

免费接口有额度：每小时 50 次、每天 200 次，三个平台合计。一次完整搜集大约用 10 到 20 次。

价格以 Monid 后台实际扣费为准。

### 4. Key 的安全

- Monid 的接口不允许网页直接跨域调用，所以页面会把请求和 Key 一起发给一个转发服务（`app/worker.js`），转发服务原样转给 `api.monid.ai`
- 转发服务不保存、不记录 Key，只接受本站页面发来的请求，代码都在这个仓库里
- 勾选「记住在这台电脑上」时，Key 只存在你自己浏览器的 localStorage 里；不勾就不存
- 不放心的话，可以按下面的方法在自己电脑上运行，Key 只在你的浏览器和本机之间传递

### 5. 自己部署

**方式一：本地运行（只需要 Python 3，不用装依赖）**

```bash
git clone https://github.com/lonely-dance-lab/viral-topic-distill.git
cd viral-topic-distill/app
python3 server.py
```

浏览器打开 http://127.0.0.1:8765 。

> 如果你想一键启动，又不想敲命令，只需要给你的 Agent 发送一句话：「帮我把 https://github.com/lonely-dance-lab/viral-topic-distill clone 下来，在 app 目录里启动本地服务，并打开页面」，剩下的交给它就行。

**方式二：部署到 Cloudflare Workers**

```bash
cd viral-topic-distill/app
cp wrangler.example.jsonc wrangler.jsonc   # 按注释填写账号 ID 和域名，不绑域名也可以
npx wrangler deploy
```

部署前请删掉 `app/public/index.html` 末尾那行 Cloudflare Web Analytics 统计代码，它只用来统计 topic.aigce.com 的访问量。

---

## 二、Agent skill

skill 比网页版做得更细：会按时长给对标频道的视频分类、算播放中位数，读爆款开头的字幕，把热评按「提问 / 抱怨 / 求推荐 / 想要更多」归类，最后生成一份本地报告，带每次调用的账单。

### 1. 安装

**方式一：一行命令（推荐）**

```bash
npx skills add lonely-dance-lab/viral-topic-distill -g
```

**方式二：git clone**

```bash
git clone https://github.com/lonely-dance-lab/viral-topic-distill.git ~/.claude/skills/viral-topic-distill
```

还要装好 Monid 命令行，对 Agent 说一句：

```
set up https://monid.ai/SKILL.md
```

装好后让 Agent「查一下 Monid 余额」，能返回余额就说明通了。

### 2. 使用

```
用爆款选题蒸馏，帮我拆一下「AI 视频」赛道，对标频道 Theoretically Media
```

Agent 会按五步走：拆赛道 → 蒸馏频道 → 读评论区和 Reddit → 对标付费平台（可选，跑之前先报价，你确认了才跑）→ 合成选题和报告。

一次完整流程大约调用 50 到 60 次免费接口，同一天可以换两三个赛道。

### 3. 报告

报告是一个纯本地网页，在工作目录的 `workbench/index.html`，双击就能打开，数据不上传。仓库里的 `workbench/` 是一次真实运行的结果，可以直接打开看。

---

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `app/public/index.html` | 网页版页面，原生 JS，不依赖任何库 |
| `app/public/sample.json` | 「先看示例结果」用的真实数据 |
| `app/worker.js` | Cloudflare Worker，只转发 `/api/*` 到 api.monid.ai |
| `app/server.py` | 本地版转发服务，接口和 Worker 一样 |
| `app/wrangler.example.jsonc` | Cloudflare 部署配置模板 |
| `SKILL.md` | Agent skill 的流程和规则 |
| `scripts/build_workbench.py` | skill 用来生成本地报告的脚本 |
| `workbench/` | 本地报告模板和一份示例数据 |

## 常见问题

**提示「额度用完」或「Rate limited」**：免费接口每小时 50 次，等提示的时间过了再试。

**某个接口提示「暂时不可用」**：服务商那边偶尔不稳定，页面会自动重试一次。还不行就先跳过。免费接口出错不扣费。

**小红书超时**：小红书接口有几家服务商，有时候某一家不稳定，换个时间再试。

**TikTok 封面图显示不出来**：TikTok 的封面链接过一段时间会失效，会显示成色块，点进去还是能看原视频。

## License

MIT
