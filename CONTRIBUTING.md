# Contributing

欢迎提交 issue / PR。

## 开发环境

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

## 代码质量

```bash
ruff check .
ruff format .
pytest -q
```

