def rewrite_query(message: str):
    """Query 改写：清洗语气词、统一同义词、抽取核心关键词。"""
    text = (message or "").strip()
    lowered = text.lower()

    # 常见同义词归一（中英混合）
    synonyms = {
        "科幻片": "科幻",
        "烧脑": "悬疑",
        "喜剧片": "喜剧",
        "爱情片": "爱情",
        "动作片": "动作",
        "nolan": "诺兰",
        "christopher nolan": "诺兰",
        "inception": "盗梦空间",
        "interstellar": "星际穿越",
        "dark knight": "黑暗骑士",
        # 动漫/日漫
        "日漫": "动画",
        "动漫": "动画",
        "动画片": "动画",
        "日本动画": "动画",
        "anime": "动画",
        "漫画": "动画",
    }
    for old, new in synonyms.items():
        lowered = lowered.replace(old, new)

    # 去掉意图词和口语噪音，让检索词更聚焦
    noise_tokens = [
        "请",
        "帮我",
        "一下",
        "可以吗",
        "谢谢",
        "我想看",
        "想看",
        "推荐",
        "给我",
        "电影",
        "片子",
        "类似",
        "那种",
        "风格",
        # 连接词/泛词，避免把多个意图拼成一个不可检索短语
        "或者",
        "和",
        "以及",
        "那",
        "这个",
        "那种",
        "什么",
        "也",
        "都",
        # 搜索失败/否定类噪音词，避免成为检索短语的一部分
        "搜不到",
        "搜索不到",
        "找不到",
        "搜索",
        "搜",
        "不到",
    ]
    for token in noise_tokens:
        lowered = lowered.replace(token, " ")

    # 标准化分隔符
    for ch in [",", "，", "。", "！", "？", "?", "!", "/", "|"]:
        lowered = lowered.replace(ch, " ")

    parts = [p.strip() for p in lowered.split() if p.strip()]
    keywords = parts[:4] if parts else []
    rewritten = " ".join(keywords).strip() or "高分"
    return {"original": text, "rewritten": rewritten, "keywords": keywords}


def detect_intent(message: str):
    m = (message or "").lower()
    if any(k in m for k in ["谁", "主演", "导演", "讲什么", "剧情", "简介", "是什么", "介绍", "演员"]):
        return "qa"
    if any(k in m for k in ["推荐", "想看", "类似", "口味", "看点什么", "recommend"]):
        return "recommend"
    return "search"

