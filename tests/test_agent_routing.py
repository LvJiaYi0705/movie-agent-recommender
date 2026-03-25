from utils.agent_nlp import detect_intent, rewrite_query


def test_detect_intent_qa():
    assert detect_intent("盗梦空间是谁主演的？") == "qa"
    assert detect_intent("星际穿越讲什么") == "qa"


def test_detect_intent_recommend():
    assert detect_intent("推荐几部诺兰风格的电影") == "recommend"
    assert detect_intent("我想看科幻烧脑的") == "recommend"


def test_detect_intent_search_default():
    assert detect_intent("黑暗骑士") == "search"


def test_rewrite_query_normalizes_synonyms_and_trims_noise():
    out = rewrite_query("请帮我推荐一下 Nolan 风格的科幻片，谢谢")
    assert out["original"]
    assert "诺兰" in out["rewritten"]
    assert "科幻" in out["rewritten"]

