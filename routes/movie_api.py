import os
from flask import Blueprint, jsonify, request
from utils.db_helper import get_db_connection
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from difflib import get_close_matches

movie_bp = Blueprint('movie_bp', __name__)

# ================= AI 推荐引擎缓存区 =================
CONTENT_SIM_MATRIX = None
MOVIE_DF_CACHE = None
MOVIE_CACHE_COUNT = None


def build_recommend_reason(movie: dict, favorite_genres: str, rated_rows: list) -> str:
    """生成推荐解释文本（用于前端展示可解释推荐）。"""
    reasons = []
    movie_genres = str(movie.get("genres") or "")
    movie_director = str(movie.get("director") or "")

    genres = [g.strip() for g in (favorite_genres or "").split(",") if g.strip()]
    matched_genres = [g for g in genres if g in movie_genres]
    if matched_genres:
        reasons.append(f"命中偏好类型：{'/'.join(matched_genres)}")

    if rated_rows:
        top_directors = [str(r.get("director") or "") for r in rated_rows[:3] if r.get("director")]
        if movie_director and movie_director in top_directors:
            reasons.append("导演风格与你高评分影片相近")

        top_genres = [str(r.get("genres") or "") for r in rated_rows[:5]]
        genre_overlap = any(g and g in movie_genres for gs in top_genres for g in gs.split(","))
        if genre_overlap:
            reasons.append("与历史高评分影片类型相似")

    if movie.get("vote_average") is not None:
        reasons.append(f"基础口碑较高（{float(movie['vote_average']):.1f}）")

    return "；".join(reasons[:3]) if reasons else "与你近期兴趣相关"


def sanitize_movie_df(df: pd.DataFrame) -> pd.DataFrame:
    """过滤明显的占位/脏记录，避免前端出现 title/director 占位展示。"""
    if df is None or df.empty:
        return df

    cleaned = df.copy()
    for col in ["title", "director", "genres", "poster_path", "release_date"]:
        if col in cleaned.columns:
            cleaned[col] = cleaned[col].astype(str).str.strip()

    if "vote_average" in cleaned.columns:
        cleaned["vote_average"] = pd.to_numeric(cleaned["vote_average"], errors="coerce")

    bad_literal_mask = (
        cleaned["title"].str.lower().isin({"title", "nan", "none"})
        | cleaned["director"].str.lower().isin({"director", "nan", "none"})
    )
    score_mask = cleaned["vote_average"].between(0, 10, inclusive="both")

    cleaned = cleaned[~bad_literal_mask & score_mask]
    cleaned = cleaned.drop_duplicates(subset=["id"], keep="first")
    return cleaned.reset_index(drop=True)


def init_content_engine():
    """初始化 AI 推荐矩阵，仅在第一次调用时运算，长驻内存"""
    global CONTENT_SIM_MATRIX, MOVIE_DF_CACHE, MOVIE_CACHE_COUNT

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS c FROM movies")
            current_count = cursor.fetchone()["c"]
    finally:
        conn.close()

    # 数据量未变化且缓存已存在，直接复用
    if CONTENT_SIM_MATRIX is not None and MOVIE_CACHE_COUNT == current_count:
        return

    print("[AI Engine] Initializing feature matrix...")
    conn = get_db_connection()
    try:
        sql = "SELECT id, title, director, genres, poster_path, vote_average, release_date FROM movies"
        with conn.cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchall()
        df = pd.DataFrame(rows)

        df = sanitize_movie_df(df)

        # 特征工程与物理加权
        df['director'] = df['director'].fillna('')
        df['genres'] = df['genres'].fillna('')
        director_clean = df['director'].astype(str).str.replace(' ', '')
        df['combined_features'] = df['genres'] + " " + (director_clean + " ") * 3

        # 中文数据为主，禁用 english 停用词，避免词表被错误清空
        tfidf = TfidfVectorizer(stop_words=None, token_pattern=r"(?u)\b\w+\b")
        tfidf_matrix = tfidf.fit_transform(df['combined_features'])

        CONTENT_SIM_MATRIX = cosine_similarity(tfidf_matrix, tfidf_matrix)
        MOVIE_DF_CACHE = df
        MOVIE_CACHE_COUNT = current_count
        print("[AI Engine] Feature matrix ready.")
    finally:
        conn.close()


def fetch_movies_by_ids(movie_ids):
    """按给定顺序返回电影列表。"""
    if not movie_ids:
        return []
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            placeholders = ",".join(["%s"] * len(movie_ids))
            cursor.execute(f"SELECT * FROM movies WHERE id IN ({placeholders})", tuple(movie_ids))
            rows = cursor.fetchall()
            movie_map = {m["id"]: m for m in rows}
            return [movie_map[mid] for mid in movie_ids if mid in movie_map]
    finally:
        conn.close()


# ================= API 接口定义 =================

@movie_bp.route('/api/movies', methods=['GET'])
def get_movies():
    """获取热门电影列表"""
    page = int(request.args.get('page', 1))
    per_page = 12
    offset = (page - 1) * per_page
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM movies ORDER BY vote_average DESC LIMIT %s OFFSET %s"
            cursor.execute(sql, (per_page, offset))
            movies = cursor.fetchall()
            return jsonify({"code": 200, "msg": "获取成功", "data": movies})
    finally:
        conn.close()


@movie_bp.route('/api/movies/<int:movie_id>', methods=['GET'])
def get_movie_detail(movie_id):
    """获取单个电影详情"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM movies WHERE id=%s LIMIT 1", (movie_id,))
            movie = cursor.fetchone()
            if not movie:
                return jsonify({"code": 404, "msg": "电影不存在", "data": None}), 404
            return jsonify({"code": 200, "msg": "获取成功", "data": movie})
    finally:
        conn.close()


@movie_bp.route('/api/movies/<int:movie_id>/credits', methods=['GET'])
def get_movie_credits(movie_id):
    """从本地数据库读取演职员。"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT cast_id, name, character_name, profile_path, cast_order
                FROM movie_cast
                WHERE movie_id=%s
                ORDER BY cast_order ASC, id ASC
                LIMIT 24
                """,
                (movie_id,),
            )
            cast_rows = cursor.fetchall()
            cast_list = [
                {
                    "id": r.get("cast_id"),
                    "name": r.get("name") or "",
                    "character": r.get("character_name") or "",
                    "profile_path": r.get("profile_path") or "",
                    "order": r.get("cast_order") or 0,
                }
                for r in cast_rows
            ]

            cursor.execute(
                """
                SELECT name, job, department
                FROM movie_crew
                WHERE movie_id=%s
                ORDER BY job ASC, name ASC
                LIMIT 12
                """,
                (movie_id,),
            )
            crew_list = cursor.fetchall()

        if not cast_list and not crew_list:
            return jsonify(
                {
                    "code": 404,
                    "msg": "本地演职员数据为空，请先运行 spider_v2.py 重新入库",
                    "data": {"cast": [], "crew": []},
                }
            ), 404

        return jsonify({"code": 200, "msg": "获取成功", "data": {"cast": cast_list, "crew": crew_list}})
    finally:
        conn.close()


@movie_bp.route('/api/search', methods=['GET'])
def search_movies():
    """模糊搜索电影"""
    keyword = request.args.get('keyword', '').strip()
    if not keyword:
        return jsonify({"code": 400, "msg": "缺少 keyword 参数", "data": []}), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            # 支持：电影名 / 简介 / 导演 的统一模糊搜索
            sql = """
                SELECT * FROM movies
                WHERE title LIKE %s OR overview LIKE %s OR director LIKE %s
                ORDER BY vote_average DESC
                LIMIT 20
            """
            search_pattern = f"%{keyword}%"
            cursor.execute(sql, (search_pattern, search_pattern, search_pattern))
            movies = cursor.fetchall()
            return jsonify({"code": 200, "msg": "搜索成功", "data": movies})
    finally:
        conn.close()


@movie_bp.route('/api/admin/stats', methods=['GET'])
def get_admin_stats():
    """管理员大屏统计数据"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) as total_movies FROM movies")
            total_movies = cursor.fetchone()['total_movies']

            cursor.execute("SELECT title, vote_average FROM movies ORDER BY vote_average DESC LIMIT 5")
            top_movies = cursor.fetchall()

            cursor.execute("SELECT COUNT(*) as count FROM movies WHERE vote_average >= 8.0")
            high_score = cursor.fetchone()['count']
            cursor.execute("SELECT COUNT(*) as count FROM movies WHERE vote_average >= 6.0 AND vote_average < 8.0")
            mid_score = cursor.fetchone()['count']
            cursor.execute("SELECT COUNT(*) as count FROM movies WHERE vote_average < 6.0")
            low_score = cursor.fetchone()['count']

            return jsonify({
                "code": 200,
                "data": {
                    "total_movies": total_movies,
                    "bar_chart": {"labels": [m['title'] for m in top_movies],
                                  "values": [m['vote_average'] for m in top_movies]},
                    "pie_chart": [
                        {"name": "8分以上 (神作)", "value": high_score},
                        {"name": "6-8分 (及格)", "value": mid_score},
                        {"name": "6分以下 (烂片)", "value": low_score}
                    ]
                }
            })
    finally:
        conn.close()


@movie_bp.route('/api/recommend/content', methods=['GET'])
def recommend_by_content():
    """AI 内容相似度推荐接口"""
    movie_title = request.args.get('title')
    if not movie_title:
        return jsonify({"code": 400, "msg": "缺少 title 参数"}), 400

    try:
        init_content_engine()
        df = sanitize_movie_df(MOVIE_DF_CACHE)
        cosine_sim = CONTENT_SIM_MATRIX

        if df is None or df.empty:
            return jsonify({"code": 500, "msg": "推荐数据为空，请重新采集电影库"}), 500

        # 标准化标题，支持大小写、前后空格与近似匹配（避免“必须完全一致”导致推荐失败）
        normalized_title_to_index = {
            str(title).strip().lower(): idx for idx, title in zip(df.index, df['title'])
        }
        normalized_input = str(movie_title).strip().lower()

        idx = normalized_title_to_index.get(normalized_input)
        if idx is None:
            # 先做“包含匹配”，支持输入标题片段、导演名、中文别名等更自然查询
            contains_mask = (
                df['title'].astype(str).str.contains(movie_title, case=False, na=False)
                | df['director'].astype(str).str.contains(movie_title, case=False, na=False)
            )
            matched_df = df[contains_mask]
            if not matched_df.empty:
                # 命中多个时优先选评分高的作为种子电影
                idx = int(matched_df.sort_values('vote_average', ascending=False).index[0])

        if idx is None:
            # Pandas 字符串匹配可能受编码影响，补充一次数据库侧 LIKE 兜底
            conn = get_db_connection()
            try:
                with conn.cursor() as cursor:
                    keyword = f"%{movie_title}%"
                    cursor.execute(
                        """
                        SELECT id
                        FROM movies
                        WHERE title LIKE %s OR director LIKE %s
                        ORDER BY vote_average DESC
                        LIMIT 1
                        """,
                        (keyword, keyword),
                    )
                    row = cursor.fetchone()
                    if row:
                        movie_id = row["id"]
                        hit = df[df["id"] == movie_id]
                        if not hit.empty:
                            idx = int(hit.index[0])
            finally:
                conn.close()

        if idx is None:
            candidates = list(normalized_title_to_index.keys())
            close = get_close_matches(normalized_input, candidates, n=1, cutoff=0.6)
            if close:
                idx = normalized_title_to_index[close[0]]
            else:
                # 最终兜底：按关键词过滤后返回高分片；再不命中则返回全站高分片，避免前端“推荐功能不可用”
                keyword_mask = (
                    df['title'].astype(str).str.contains(movie_title, case=False, na=False)
                    | df['director'].astype(str).str.contains(movie_title, case=False, na=False)
                    | df['genres'].astype(str).str.contains(movie_title, case=False, na=False)
                )
                keyword_candidates = df[keyword_mask].sort_values('vote_average', ascending=False).head(6)
                if not keyword_candidates.empty:
                    return jsonify({
                        "code": 200,
                        "msg": f"未精确命中片名，已按关键词“{movie_title}”返回推荐",
                        "data": keyword_candidates.to_dict('records')
                    })

                fallback = df.sort_values('vote_average', ascending=False).head(6)
                return jsonify({
                    "code": 200,
                    "msg": f"库中未找到“{movie_title}”，已返回平台高分推荐",
                    "data": fallback.to_dict('records')
                })

        sim_scores = list(enumerate(cosine_sim[idx]))
        sim_scores = sorted(sim_scores, key=lambda x: x[1], reverse=True)
        top_movie_indices = [i[0] for i in sim_scores[1:7]]  # 推荐前 6 部

        recommendations = df.iloc[top_movie_indices].to_dict('records')
        return jsonify({"code": 200, "msg": "推荐成功", "data": recommendations})
    except Exception as e:
        return jsonify({"code": 500, "msg": str(e)}), 500


@movie_bp.route('/api/recommend/personalized', methods=['GET'])
def recommend_personalized():
    """混合推荐：用户行为 + 内容相似度 + 偏好类型"""
    user_id = request.args.get("user_id", type=int)
    if not user_id:
        return jsonify({"code": 400, "msg": "缺少 user_id 参数"}), 400

    init_content_engine()
    df = sanitize_movie_df(MOVIE_DF_CACHE)
    cosine_sim = CONTENT_SIM_MATRIX
    if df is None or df.empty:
        return jsonify({"code": 500, "msg": "推荐数据为空"}), 500

    movie_id_to_idx = {int(mid): idx for idx, mid in zip(df.index, df["id"])}

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, username, favorite_genres FROM users WHERE id=%s", (user_id,))
            user = cursor.fetchone()
            if not user:
                return jsonify({"code": 404, "msg": "用户不存在"}), 404

            favorite_genres = (user.get("favorite_genres") or "").strip()
            cursor.execute(
                """
                SELECT movie_id, rating
                FROM user_ratings
                WHERE user_id=%s
                ORDER BY rating DESC, updated_at DESC
                LIMIT 30
                """,
                (user_id,),
            )
            rating_rows = cursor.fetchall()
            rated_movie_ids_for_reason = [int(r["movie_id"]) for r in rating_rows if r.get("movie_id")]
            rated_movie_rows = []
            if rated_movie_ids_for_reason:
                placeholders = ",".join(["%s"] * len(rated_movie_ids_for_reason))
                cursor.execute(
                    f"""
                    SELECT id, title, director, genres, vote_average
                    FROM movies
                    WHERE id IN ({placeholders})
                    ORDER BY vote_average DESC
                    LIMIT 10
                    """,
                    tuple(rated_movie_ids_for_reason),
                )
                rated_movie_rows = cursor.fetchall()

            rated_movie_ids = set()
            sim_acc = {}
            if rating_rows:
                for row in rating_rows:
                    mid = int(row["movie_id"])
                    rating = float(row["rating"])
                    rated_movie_ids.add(mid)
                    idx = movie_id_to_idx.get(mid)
                    if idx is None:
                        continue
                    for cand_idx, sim in enumerate(cosine_sim[idx]):
                        cand_mid = int(df.iloc[cand_idx]["id"])
                        if cand_mid in rated_movie_ids:
                            continue
                        sim_acc[cand_mid] = sim_acc.get(cand_mid, 0.0) + float(sim) * max(0.1, rating / 5.0)

            genres = [g.strip() for g in favorite_genres.split(",") if g.strip()] if favorite_genres else []
            if genres:
                for _, row in df.iterrows():
                    mid = int(row["id"])
                    if mid in rated_movie_ids:
                        continue
                    movie_genres = str(row.get("genres", ""))
                    genre_hit = any(g in movie_genres for g in genres)
                    if genre_hit:
                        sim_acc[mid] = sim_acc.get(mid, 0.0) + 0.6

            if sim_acc:
                # 融合电影基础质量得分，避免低质电影靠单一相似度冲到前列
                for _, row in df.iterrows():
                    mid = int(row["id"])
                    if mid in sim_acc:
                        sim_acc[mid] += float(row.get("vote_average", 0.0)) / 20.0
                top_ids = [mid for mid, _ in sorted(sim_acc.items(), key=lambda x: x[1], reverse=True)[:5]]
                movies = fetch_movies_by_ids(top_ids)
            else:
                if genres:
                    where_parts = ["genres LIKE %s" for _ in genres]
                    sql = f"""
                        SELECT * FROM movies
                        WHERE {' OR '.join(where_parts)}
                        ORDER BY vote_average DESC
                        LIMIT 5
                    """
                    params = tuple(f"%{g}%" for g in genres)
                    cursor.execute(sql, params)
                    movies = cursor.fetchall()
                else:
                    movies = []

                if not movies:
                    cursor.execute("SELECT * FROM movies ORDER BY vote_average DESC LIMIT 5")
                    movies = cursor.fetchall()

            return jsonify(
                {
                    "code": 200,
                    "msg": "个性化推荐成功",
                    "data": movies,
                    "reasons": {
                        str(m.get("id")): build_recommend_reason(m, favorite_genres, rated_movie_rows) for m in movies
                    },
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "favorite_genres": favorite_genres,
                    },
                }
            )
    finally:
        conn.close()


@movie_bp.route('/api/user/rate', methods=['POST'])
def rate_movie():
    """用户评分接口（1-5 分）。"""
    payload = request.get_json(silent=True) or {}
    user_id = payload.get("user_id")
    movie_id = payload.get("movie_id")
    rating = float(payload.get("rating", 0))

    if not user_id or not movie_id or rating <= 0:
        return jsonify({"code": 400, "msg": "缺少参数或评分无效"}), 400
    if rating < 1 or rating > 5:
        return jsonify({"code": 400, "msg": "评分必须在 1-5 之间"}), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM users WHERE id=%s", (user_id,))
            if not cursor.fetchone():
                return jsonify({"code": 404, "msg": "用户不存在"}), 404

            cursor.execute("SELECT id FROM movies WHERE id=%s", (movie_id,))
            if not cursor.fetchone():
                return jsonify({"code": 404, "msg": "电影不存在"}), 404

            cursor.execute(
                """
                INSERT INTO user_ratings (user_id, movie_id, rating)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE rating = VALUES(rating)
                """,
                (user_id, movie_id, rating),
            )
        conn.commit()
        return jsonify({"code": 200, "msg": "评分已保存"})
    finally:
        conn.close()