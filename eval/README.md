# Evaluation

目前提供一个轻量的 **Agent 意图识别回归评测**：验证 `/api/agent/chat` 对典型输入是否能路由到正确分支（`search` / `recommend` / `qa`）。

## How to run

1) 启动后端：

```bash
python app.py
```

2) 运行评测（默认打到本机 `http://127.0.0.1:5000`）：

```bash
python eval/run_eval.py
```

生成：

- `eval/report.md`

## 自定义

- 换 base url：

```bash
python eval/run_eval.py --base-url http://127.0.0.1:5000
```

- 扩充 case：编辑 `eval/agent_intent_cases.jsonl`（JSONL，每行一条）并重新运行。

