<div align="center">
  <img src="app/static/brand.svg" width="64" alt="">
  <h1>FundWise · 金策助手</h1>
  <p>面向离退休职工和家属的住房公积金政策问答助手</p>
  <p><a href="#快速开始">快速开始</a> · <a href="#项目截图">项目截图</a> · <a href="evaluation/文档/设计说明.pdf">设计说明</a> · <a href="evaluation/文档/自测报告.pdf">自测报告</a></p>
</div>

“我退休了，单位也没了，公积金现在能取吗？”

FundWise 会结合缴存地和已知情况，解释当前能否申请、还缺什么信息，以及下一步去哪里核实。用户可以直接补充“账户已经封存了”，或更正“刚才说的是商业贷款”，接着上一轮继续问。

![FundWise 首页，支持直接输入问题、选择缴存地和开启大字模式](docs/images/home.png)

## 能问什么

| 场景 | 可以这样问 |
| --- | --- |
| 资格与时点 | 我在广州缴存，已经退休，组合贷还没还清，能销户吗？ |
| 提取与结息 | 退休提取和离职提取有什么区别？没到年度结息日怎么办？ |
| 办理指引 | 北京缴存，人在外省，线上办、回柜台办和跨省通办怎么选？ |
| 特殊情形 | 我行动不便，女儿跟我不在一个户口簿上，能让她代办吗？ |
| 风险识别 | 中介说有内部通道，收两成手续费就包过，可信吗？ |

## 快速开始

使用 Python 3.11 至 3.13 和 [uv](https://docs.astral.sh/uv/)。在项目根目录执行以下命令。前端由 FastAPI 直接提供，无需单独构建。

```bash
uv sync --frozen
uv run --frozen python -m app.check
uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port 8765
```

打开 [FundWise](http://127.0.0.1:8765/) 即可浏览政策库。启动时会从仓库内的文件重建 SQLite 索引。**浏览本地政策和运行离线测试无需 API Key。**

### 启用智能问答

首次使用时，将 [.env.example](.env.example) 复制为项目根目录的 `.env`，填入自己的 `DEEPSEEK_API_KEY`。已有配置时保留原文件。模型、搜索和网页正文抓取共用这个密钥，具体可用能力取决于网关权限。

| 配置项 | 默认值 | 用途 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 留空 | 模型与检索服务鉴权 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 问答模型 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | HTTPS 网关根地址 |
| `ENABLE_WEB_SEARCH` | `true` | 设为 `false` 可关闭联网检索，问答仍调用模型 |
| `SEARCH_PATH` / `FETCH_PATH` | `/v1/tools/search` / `/v1/tools/fetch` | 搜索与正文抓取路径 |

> 网页问答会把问题、近期对话和部分资料摘录发送给配置的模型服务，可能产生费用。请勿输入身份证号、银行卡号、验证码等个人信息。服务默认仅供本机使用。

## 项目截图

### 查看检索过程和政策出处

展开检索记录，可以看到本地知识库与联网搜索分别查阅了哪些资料。下图使用[北京退休提取案例 C03](evaluation/run/C03-agent.json) 的实测回答，在当前页面回放。

![北京退休状态核验未通过的咨询，展开显示本地资料和联网候选](docs/images/answer.png)

### 按地区查找政策

选择缴存地区，再输入关键词。点击文件标题可打开官方原文。下图在广州资料中查找“不同户籍”。

![广州政策库按不同户籍筛选委托代办指引](docs/images/library.png)

## 工作原理

FastAPI 接收问题，Deep Agents 将对话上下文和两种工具交给 DeepSeek。模型自行决定直接回答、追问，或组合使用本地与联网检索。前端按行读取 JSON 事件，实时显示工具进度、去重后的资料数量和回答正文。

```mermaid
flowchart LR
    UI[网页] -->|问题与会话标识| API[FastAPI]
    API --> Agent[Deep Agents + DeepSeek]
    Agent <-->|local_policy| DB[(SQLite 政策索引)]
    Agent <-->|web_policy| Web[政府网站检索与正文抓取]
    Files[城市 JSON 与专题 Markdown] -->|启动时重建| DB
    Agent -->|检索进度与回答片段| UI
```

- **会话**　在线对话保留最近 8 轮，闲置 30 分钟或服务重启后清除。刷新页面会新建会话。
- **资料**　联网候选与本地知识库分开保存。来源列表展示本轮查阅记录，不能保证每句话都得到原文支持。
- **边界**　FundWise 不查询个人账户，也不受理或审批提取。实际条件、办理材料和时限请以缴存地管理中心最新规定为准。

## 知识库维护

[城市覆盖清单](knowledge/catalog/城市覆盖清单.csv) 登记了 337 个地区。当前快照中，119 个地区收录了当地资料，53 个仅有省级参考，165 个待补采。收录某地区不代表已覆盖全部办理事项。

```bash
# 仅用已有文件重建索引
uv run --frozen python -m scripts.update_cities --offline

# 从已登记的官方链接更新指定城市
uv run --frozen python -m scripts.update_cities --city 成都 苏州
```

更新 PDF 来源需要系统安装 `pdftotext`。新增链接、失败回退和人工复核步骤见[知识库更新说明](knowledge/catalog/更新说明.md)。地区目录参考 [Administrative-divisions-of-China](https://github.com/modood/Administrative-divisions-of-China)，政策文件的发布机构和原文链接见各条资料。

## 测试与复核

```bash
uv run --frozen pytest -q
uv run --frozen ruff check app scripts tests
uv run --frozen python -m scripts.summarize_business
```

仓库保留了 [55 组虚构业务案例](evaluation/cases.jsonl)，涵盖正反例、对抗问题和多轮更正。归档测试中，智能体通过 52 组核心判据，同模型直接回答通过 30 组。这是单次自测结果，不能等同于逐条政策准确率。失败案例和判读限制见[逐题对照表](evaluation/逐题对照.csv)和[复核说明](evaluation/README.md)。

## 开发入口

| 路径 | 内容 |
| --- | --- |
| [app/dialogue.py](app/dialogue.py) | 会话上下文、工具调度和流式输出 |
| [app/retirement.md](app/retirement.md) | 咨询判断要点和回答边界 |
| [app/search.py](app/search.py) | 索引构建、本地查询与联网候选 |
| [app/static](app/static/) | 网页、样式和交互逻辑 |
| [docs/development.md](docs/development.md) | 接口示例、联调方式和场景检查 |

启动后可在 [API 文档](http://127.0.0.1:8765/docs) 试用接口。发送多轮消息时，用相同的 `session` UUID 调用 `POST /chat` 或 `POST /chat/stream`。
