# AI 电影推荐平台（含对话式 Agent）

一个可本地运行的电影推荐系统：集成 **内容相似度推荐**、**用户个性化推荐**，并提供一个“对话式电影顾问 Agent”将自然语言需求路由到检索/推荐/问答能力。

- **亮点**：Query 改写 + 意图识别 + 多策略兜底（避免“搜不到/推荐失败”）的轻量 Agent 编排
- **可解释性**：个性化推荐会返回推荐理由（偏好类型命中/导演风格相近/口碑等）
- **工程化**：环境变量隔离（`.env`）、接口化后端（Flask）、前端可直接打开 HTML 体验

## Demo

- **首页**：`frontend/index.html`（包含内容推荐、对话式 Agent、个性化推荐、登录/注册）
- **详情页**：`frontend/movie_detail.html`（详情 + 本地演职员信息 + 评分 + 相似推荐）

> 你可以用录屏工具录一个 20~40 秒短视频/GIF（首页发送一句话 → Agent 给推荐 → 点击进详情页 → 打分 → 个性化推荐），放到 README 这里会非常加分。

## Architecture

```mermaid
flowchart TD
  User[User] --> Frontend[Frontend_HTML]
  Frontend --> Backend[Flask_API]

  Backend --> Agent[AgentOrchestrator]
  Agent --> Rewrite[QueryRewrite]
  Agent --> Intent[IntentRouter]
  Intent -->|search| Search[DBSearch]
  Intent -->|recommend| Personal[PersonalizedRecommend]
  Intent -->|qa| QA[FieldBasedQA]

  Backend --> ContentRec[ContentBasedRecommend_TFIDF]
  Backend --> Credits[CreditsFromLocalDB]

  Search --> MySQL[(MySQL)]
  Personal --> MySQL
  QA --> MySQL
  ContentRec --> MySQL
  Credits --> MySQL
```

## Tech stack

- **Backend**: Flask + Flask-CORS
- **DB**: MySQL（`movie_db`）
- **Recommend**: TF-IDF + cosine similarity（内容相似度） + 行为/偏好混合推荐
- **Agent（轻量）**: query 改写 + 意图识别 + 多分支策略（搜索/推荐/问答）+ 兜底

## Quickstart（本地跑起来）

### 1) 安装依赖

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2) 配置环境变量

复制 `.env.example` 为 `.env`，然后填入：

- `TMDB_API_KEY`: 用于爬虫/演职员相关数据
- `MYSQL_PASSWORD`: 你的 MySQL root 密码（建议不要使用默认值）

### 3) 准备 MySQL

确保本地有 MySQL，并创建数据库：

```sql
CREATE DATABASE movie_db DEFAULT CHARACTER SET utf8mb4;
```

启动后端（会自动初始化业务表结构）：

```bash
python app.py
```

看到提示：

- `Movie backend started: http://127.0.0.1:5000`

### 4) 打开前端体验

直接用浏览器打开：

- `frontend/index.html`

前端默认请求 `http://127.0.0.1:5000`。

## 生成/清洗数据（可选但建议）

> 若数据库没电影数据，推荐与搜索会体验较差；建议先采集入库。

- **采集电影与演职员入库**：

```bash
python spider_v2.py
```

- **清洗电影表脏数据**（会在 DB 中创建备份表，谨慎使用）：

```bash
python clean_data_pipeline.py --dry-run
python clean_data_pipeline.py --apply
```

- **生成模拟评分数据**（用于协同过滤/个性化实验）：

```bash
python generate_mock_ratings.py
```

## API 一览（核心）

- **对话式 Agent**：`POST /api/agent/chat`
  - 输入：`{"message": "...", "user_id": 1}`
  - 输出：`intent` + `reply` + `movies` + `query_rewrite`
- **内容相似度推荐**：`GET /api/recommend/content?title=...`
- **个性化推荐**：`GET /api/recommend/personalized?user_id=...`
- **电影列表**：`GET /api/movies?page=1`
- **电影详情**：`GET /api/movies/<id>`
- **演职员**：`GET /api/movies/<id>/credits`

## 数据与隐私

- 不要把 `.env` 提交到 GitHub（仓库已在 `.gitignore` 中忽略）
- 本项目默认使用本地 MySQL；如你要上传示例数据，请先做脱敏/抽样

## Evaluation（离线回归评测）

目前内置一个轻量的“对话式 Agent 路由”回归评测：

```bash
# 先启动后端
python app.py

# 再跑评测
python eval/run_eval.py
```

输出：`eval/report.md`

## Observability（运行轨迹）

`/api/agent/chat` 会把请求/路由/响应写入 `runs/trace.jsonl`（默认被 `.gitignore` 忽略，避免误提交）。

- 查看统计：

```bash
python tools/trace_stats.py
```

## Results（建议你跑完后填）

> 这里放“指标 + 对比 + 消融”的结果，是**简历含金量**的核心。你可以先留空，跑通评测后再补齐。

- **Agent intent pass rate（eval/agent_intent_cases.jsonl）**：`__%`
- **Latency p50/p95（/api/agent/chat）**：`__ms / __ms`
- **失败原因 Top3（trace.jsonl）**：`__`

## 简历写法（模板）

见 `docs/RESUME_BULLETS.md`。

## License

MIT License（见 `LICENSE`）。

