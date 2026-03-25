import time

from flask import Blueprint, jsonify, request

from utils.db_helper import get_db_connection
from utils.agent_nlp import detect_intent, rewrite_query
from utils.trace_writer import append_jsonl, new_trace_id

agent_bp = Blueprint("agent_bp", __name__)


def _search_movies(keyword: str, limit: int = 6):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            pattern = f"%{keyword}%"
            cursor.execute(
                """
                SELECT * FROM movies
                WHERE title LIKE %s OR overview LIKE %s OR director LIKE %s OR genres LIKE %s
                ORDER BY vote_average DESC
                LIMIT %s
                """,
                (pattern, pattern, pattern, pattern, limit),
            )
            return cursor.fetchall()
    finally:
        conn.close()


def _top_rated_movies(limit: int = 5):
    """按评分高低取 Top，用于兜底，避免 keyword LIKE 失效。"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT * FROM movies
                ORDER BY vote_average DESC
                LIMIT %s
                """,
                (limit,),
            )
            return cursor.fetchall()
    finally:
        conn.close()


def _personalized_movies(user_id: int, limit: int = 5):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT favorite_genres FROM users WHERE id=%s", (user_id,))
            user = cursor.fetchone()
            if not user:
                return []
            fav = (user.get("favorite_genres") or "").strip()
            if fav:
                genres = [g.strip() for g in fav.split(",") if g.strip()]
                if genres:
                    where_parts = ["genres LIKE %s" for _ in genres]
                    cursor.execute(
                        f"""
                        SELECT * FROM movies
                        WHERE {' OR '.join(where_parts)}
                        ORDER BY vote_average DESC
                        LIMIT %s
                        """,
                        tuple([f"%{g}%" for g in genres] + [limit]),
                    )
                    rows = cursor.fetchall()
                    if rows:
                        return rows
            cursor.execute("SELECT * FROM movies ORDER BY vote_average DESC LIMIT %s", (limit,))
            return cursor.fetchall()
    finally:
        conn.close()


def _answer_movie_question(rewritten_keyword: str):
    """简易 RAG：先检索电影，再基于本地字段拼装回答。"""
    movies = _search_movies(rewritten_keyword, limit=3)
    if not movies:
        return {
            "reply": f"我没在本地库中找到“{rewritten_keyword}”的相关电影。",
            "movies": [],
        }

    top = movies[0]
    title = top.get("title") or "未知片名"
    director = top.get("director") or "未知导演"
    genres = top.get("genres") or "未知类型"
    release_date = top.get("release_date") or "未知日期"
    vote = top.get("vote_average")
    vote_text = f"{float(vote):.1f}" if vote is not None else "N/A"
    overview = (top.get("overview") or "暂无简介").strip()
    if len(overview) > 120:
        overview = overview[:120] + "..."

    reply = (
        f"《{title}》由{director}执导，类型偏{genres}，上映日期为{release_date}，"
        f"当前评分约 {vote_text}。剧情概述：{overview}"
    )
    return {"reply": reply, "movies": movies}


@agent_bp.route("/api/agent/chat", methods=["POST"])
def chat_with_agent():
    """
    轻量对话式电影顾问 Agent：
    - 解析用户自然语言
    - 调用搜索或个性化推荐
    - 返回可读回复 + 结构化电影建议
    """
    trace_id = new_trace_id()
    started = time.perf_counter()

    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    user_id = payload.get("user_id")

    append_jsonl(
        {
            "type": "agent_request",
            "trace_id": trace_id,
            "user_id": user_id,
            "message": message,
        }
    )

    if not message:
        append_jsonl(
            {
                "type": "agent_error",
                "trace_id": trace_id,
                "category": "bad_request",
                "detail": "empty_message",
            }
        )
        return jsonify({"code": 400, "msg": "message 不能为空"}), 400

    rewrite = rewrite_query(payload.get("keyword") or message)
    intent = detect_intent(message)

    append_jsonl(
        {
            "type": "agent_route",
            "trace_id": trace_id,
            "intent": intent,
            "query_rewrite": rewrite,
        }
    )

    try:
        if intent == "recommend":
            movies = (
                _personalized_movies(int(user_id), limit=5)
                if user_id
                else _search_movies(rewrite["rewritten"], limit=5)
            )
            reply = (
                f"我根据你的需求给你找了 {len(movies)} 部电影。"
                + ("已优先结合你的个性化偏好。" if user_id else "你登录后我还能给更个性化的推荐。")
            )
            resp = {
                "code": 200,
                "msg": "成功",
                "data": {
                    "intent": "recommend",
                    "reply": reply,
                    "movies": movies,
                    "query_rewrite": rewrite,
                    "trace_id": trace_id,
                },
            }
            append_jsonl(
                {
                    "type": "agent_response",
                    "trace_id": trace_id,
                    "intent": "recommend",
                    "movie_count": len(movies),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            )
            return jsonify(resp)

        if intent == "qa":
            qa = _answer_movie_question(rewrite["rewritten"])
            resp = {
                "code": 200,
                "msg": "成功",
                "data": {
                    "intent": "qa",
                    "reply": qa["reply"],
                    "movies": qa["movies"],
                    "query_rewrite": rewrite,
                    "trace_id": trace_id,
                },
            }
            append_jsonl(
                {
                    "type": "agent_response",
                    "trace_id": trace_id,
                    "intent": "qa",
                    "movie_count": len(qa.get("movies") or []),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                }
            )
            return jsonify(resp)

        movies = _search_movies(rewrite["rewritten"], limit=5)
        if movies:
            reply = f"我帮你按“{rewrite['rewritten']}”查到了 {len(movies)} 部相关电影。"
        else:
            # 兜底：至少返回一些高分内容，避免“什么也搜索不到”的体验问题
            movies = _top_rated_movies(limit=5)
            reply = (
                f"我没在库里找到“{rewrite['rewritten']}”的直接匹配，"
                f"先给你推荐 {len(movies)} 部平台高分电影。"
            )
        resp = {
            "code": 200,
            "msg": "成功",
            "data": {
                "intent": "search",
                "reply": reply,
                "movies": movies,
                "query_rewrite": rewrite,
                "trace_id": trace_id,
            },
        }
        append_jsonl(
            {
                "type": "agent_response",
                "trace_id": trace_id,
                "intent": "search",
                "movie_count": len(movies),
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        )
        return jsonify(resp)
    except Exception as e:
        append_jsonl(
            {
                "type": "agent_error",
                "trace_id": trace_id,
                "category": "exception",
                "detail": f"{type(e).__name__}: {e}",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        )
        raise
