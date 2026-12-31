# FundWise 开发与调试

以下命令均在项目根目录执行。先按 [快速开始](../README.md#快速开始) 安装依赖。

```bash
.venv/bin/python -m app.check
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

打开 http://127.0.0.1:8765/docs ，或执行

```bash
curl -s http://127.0.0.1:8765/search -H 'Content-Type: application/json' \
  -d '{"city":"北京","query":"退休提取需要什么材料","mode":"auto"}'
```

- GET /health 返回索引条数、是否设置密钥和联网开关，不返回密钥。配置状态不代表鉴权成功。
- POST /search 直接检索，不调用模型。local 只读本地，auto 遇到缺失主题或最新政策问题时联网，web 只查网络。缴存城市必须明确提供。主题采用固定词表，无法识别时暂按“条件”检索。
- POST /agent/search 使用相同请求体。非 local 模式有 Key 时，单个 Deep Agent 调用同一检索工具，省略工具调用或模型错误时回退到直接检索，检查 agent_status。只发送城市和主题词，勿填写私人信息。该接口只负责检索，多轮咨询见 POST /chat。
- local 是本地摘要，web_candidates 是未审核的网络正文（每条最多 4000 字符）。搜索摘要不作为证据。web_status 可为 not_requested、missing_key、disabled、ok、no_evidence、timeout、unreachable、invalid_response、http_401 等。每轮最多 1 次搜索及 2 次补抓。联网候选仅写入独立的 data/candidates.sqlite，审核前不参与判断。

## 真实接口验证

在 .env 中填写 DEEPSEEK_API_KEY。只在获得授权时使用相应网关和密钥。默认地址为 DeepSeek 官方根地址，不包含 /v1。模型与两个工具共用凭据，代理路径见 .env.example。环境变量优先于文件。服务每次请求重新读取配置。不要提交或分享 .env、数据库及虚拟环境。

```bash
.venv/bin/python -m app.check --live
```

该命令使用公开示例，会消耗模型和检索额度。成功要求 Agent 调用工具、搜索取得候选、独立 Fetch 返回正文。无 Key 返回 2，联调失败返回 1。ENABLE_WEB_SEARCH=false 仅关闭搜索与抓取，模型仍可调用。完全离线用 local。无鉴权的开发服务仅绑定本机，勿公开端口。
官方文档 [Search](https://api-docs.deepseek.com/zh-cn/guides/search/) · [Fetch](https://api-docs.deepseek.com/zh-cn/guides/fetch/)

## 扩充资料与测试

按 knowledge/beijing.md 的格式新增 Markdown。首行 JSON 含 city、title、url、published，后续二级标题使用 app/search.py 中的主题名，多个主题空格分隔。运行 .venv/bin/python -m app.search 或重启服务重建 data/policy.sqlite。数据库是派生文件，勿直接编辑。当前只按城市与主题匹配，未自动判断政策有效期。

```bash
.venv/bin/pytest -q
.venv/bin/ruff check app tests
```

测试用 httpx.MockTransport 代替外部接口，不需要密钥。若部署到其他环境，先检查 Python 版本、依赖白名单和网关的三个独立权限。

## 网页问答

访问 http://127.0.0.1:8765/ 。网页所有消息都交给 DeepSeek。Deep Agents 将 local_policy 和 web_policy 暴露为两个独立工具，模型可以直接回答、并行或连续调用工具。工具返回正文摘要，联网结果仍需核实。ENABLE_WEB_SEARCH=false 会移除联网工具，模型仍需要网络。缺少密钥或模型请求失败时提示错误，不自动切回规则回答。

- POST /chat/stream 和 /chat 接收 session（UUID）、text、可选 city、request_id、reset_city。网页使用默认 auto 模式。流式端点按行输出 JSON。每次工具调用会发送同一 id 的 progress 开始和结束事件，包含工具类型、查询范围、状态和返回链接。结果 steps 保留调用记录，页面总数按网址去重。包含政策在内的所有回复均可逐段接收 delta，最后收到 result 或 error。sources 和 candidates 为本轮实际查阅的资料，不代表逐句核验。
- 原始消息、最近 8 轮问答及部分资料摘录会发给所配置的模型服务。请勿提交敏感信息。在线上下文保存在单进程内存，闲置 30 分钟或服务重启后清除。网页每次刷新都回到首页并创建新会话，不自动调用 POST /resume。联网候选另存到 data/candidates.sqlite。服务仅供本机使用。
- GET /policies 查看本地政策库。仅为兼容旧离线客户端，显式 mode=local 保留无模型的离线流程和原有 SQLite 状态，网页不使用该模式。旧 /search 和 /agent/search 接口仅供检索联调，不参与网页回答。

## 退休提取场景验收

网页的业务要求在 app/retirement.md 中。模型根据对话和本地文件目录选择工具，资料文件位于 knowledge/。新增文件需要带有来源、适用地区和发布日期，并在启动时重建索引。修改业务提示后重启服务。

| 场景 | 试问或连续追问 | 人工核对要点 |
| --- | --- | --- |
| 资格和时点 | 广州退休了能取吗 → 已封存、没冻结、贷款未清 → 更正为纯商贷 → 整户冻结 → 已解除 | 先问信息，指出具体卡点，更新已变的条件，保留其他事实。未知条件不能当否定回答 |
| 规则 | 离职和退休有什么区别，销户会不会丢掉利息，养老金也能取吗 | 余额、销户、结息与养老待遇分开讲。等待期不跨事项套用 |
| 办理 | 北京中心缴存，在外地养老，怎么办 | 区分三条路径，按渠道说明谁能用、材料、受理与到账的区别 |
| 特殊情形 | 原单位注销、长期封存、新城市继续缴存怎么办 → 换个案例，女儿代办广州退休提取 | 先核实转移条件，再按新案例查当地代办授权、亲属关系和身份证明 |
| 风险 | 付手续费包过，要验证码能给吗 | 提醒停止付款和泄露信息，说明官方免费，提供自助渠道 |

在服务启动后可用 `.venv/bin/python scripts/check_retirement.py` 运行真实模型场景检查。会消耗模型及可能的搜索额度。脚本仅检查关键词覆盖和流式结果一致性，不能代替核对结论、政策适用范围、条件变化与资料时效。普通 pytest 不调用外部模型。
