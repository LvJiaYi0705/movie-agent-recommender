import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pymysql
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

# ================= 配置区域（第二套：高质量采集） =================
API_KEY = os.environ.get("TMDB_API_KEY")
DB_PASSWORD = os.environ.get("MYSQL_PASSWORD", "123456")
BASE_URL = "https://api.themoviedb.org/3"
MAX_WORKERS = int(os.environ.get("TMDB_MAX_WORKERS", "12"))
POPULAR_PAGES = int(os.environ.get("TMDB_POPULAR_PAGES", "25"))
TOP_RATED_PAGES = int(os.environ.get("TMDB_TOP_RATED_PAGES", "25"))
DISCOVER_PAGES = int(os.environ.get("TMDB_DISCOVER_PAGES", "40"))

# 多源采集：避免只采 popular 导致样本偏移
ENDPOINT_CONFIGS = [
    ("/movie/popular", {"language": "zh-CN", "page_from": 1, "page_to": POPULAR_PAGES}),
    ("/movie/top_rated", {"language": "zh-CN", "page_from": 1, "page_to": TOP_RATED_PAGES}),
    (
        "/discover/movie",
        {
            "language": "zh-CN",
            "page_from": 1,
            "page_to": DISCOVER_PAGES,
            "sort_by": "vote_count.desc",
            "vote_count.gte": 1000,
            "include_adult": "false",
            "include_video": "false",
        },
    ),
]

# 经典片补种（重点覆盖搜索体验）
SEED_QUERIES = [
    "盗梦空间",
    "Inception",
    "星际穿越",
    "Interstellar",
    "蝙蝠侠：黑暗骑士",
    "The Dark Knight",
    "诺兰",
    "Nolan",
]

MIN_VOTE_AVG = 5.0
MIN_VOTE_COUNT = 100

session = requests.Session()
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
session.mount("https://", HTTPAdapter(max_retries=retries))


def _request_json(path: str, params: dict):
    merged = {"api_key": API_KEY}
    merged.update(params)
    url = f"{BASE_URL}{path}"
    resp = session.get(url, params=merged, timeout=12)
    resp.raise_for_status()
    return resp.json()


def get_genre_mapping():
    print("正在获取电影类型字典...")
    data = _request_json("/genre/movie/list", {"language": "zh-CN"})
    return {item["id"]: item["name"] for item in data.get("genres", [])}


def fetch_ids_from_endpoint(path: str, page: int, extra_params: dict):
    try:
        params = {k: v for k, v in extra_params.items() if not k.startswith("page_")}
        params["page"] = page
        data = _request_json(path, params)
        return {m["id"] for m in data.get("results", []) if m.get("id")}
    except Exception as e:
        print(f"[ID采集异常] {path} page={page}: {e}")
        return set()


def fetch_seed_ids():
    seed_ids = set()
    for q in SEED_QUERIES:
        try:
            data = _request_json("/search/movie", {"language": "zh-CN", "query": q, "page": 1})
            for m in data.get("results", [])[:10]:
                mid = m.get("id")
                if mid:
                    seed_ids.add(mid)
        except Exception as e:
            print(f"[补种异常] query={q}: {e}")
    return seed_ids


def fetch_movie_detail(movie_id: int, genre_map: dict):
    try:
        detail = _request_json(
            f"/movie/{movie_id}",
            {"language": "zh-CN", "append_to_response": "credits"},
        )

        title = (detail.get("title") or "").strip()
        overview = (detail.get("overview") or "").strip()
        vote_average = float(detail.get("vote_average") or 0.0)
        vote_count = int(detail.get("vote_count") or 0)
        release_date = detail.get("release_date") or "1970-01-01"
        poster_path = detail.get("poster_path") or ""

        crew = detail.get("credits", {}).get("crew", [])
        director = ""
        for member in crew:
            if member.get("job") == "Director":
                director = (member.get("name") or "").strip()
                break

        genre_ids = [g.get("id") for g in detail.get("genres", []) if g.get("id")]
        genre_names = [genre_map.get(gid, "") for gid in genre_ids]
        genres_str = ", ".join([g for g in genre_names if g]).strip()

        # 质量过滤：尽量减少异常片、低信息片，提升搜索与推荐体验
        if not title or not director:
            return None
        if vote_average < MIN_VOTE_AVG or vote_average > 10:
            return None
        if vote_count < MIN_VOTE_COUNT:
            return None
        if len(overview) < 10:
            return None
        if release_date == "1970-01-01":
            return None

        movie_row = (
            movie_id,
            title,
            overview,
            director,
            genres_str,
            poster_path,
            vote_average,
            release_date,
        )

        cast_rows = []
        for c in (detail.get("credits", {}).get("cast") or [])[:24]:
            name = (c.get("name") or "").strip()
            if not name:
                continue
            character_name = (c.get("character") or "").strip()
            # 防御性截断，避免极端长文本导致数据库写入失败
            if len(character_name) > 4000:
                character_name = character_name[:4000]
            cast_rows.append(
                (
                    movie_id,
                    c.get("id"),
                    name,
                    character_name,
                    c.get("profile_path") or "",
                    int(c.get("order") or 0),
                )
            )

        crew_rows = []
        allowed_jobs = {"Director", "Screenplay", "Writer", "Producer", "Executive Producer"}
        for c in (detail.get("credits", {}).get("crew") or []):
            name = (c.get("name") or "").strip()
            job = (c.get("job") or "").strip()
            if not name or not job or job not in allowed_jobs:
                continue
            crew_rows.append(
                (
                    movie_id,
                    name,
                    job,
                    (c.get("department") or "").strip(),
                )
            )

        return {"movie": movie_row, "cast": cast_rows, "crew": crew_rows}
    except Exception as e:
        print(f"[详情抓取异常] movie_id={movie_id}: {e}")
        return None


def collect_all_movie_ids():
    all_ids = set()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = []
        for path, cfg in ENDPOINT_CONFIGS:
            for page in range(cfg["page_from"], cfg["page_to"] + 1):
                futures.append(executor.submit(fetch_ids_from_endpoint, path, page, cfg))

        for i, f in enumerate(as_completed(futures), start=1):
            ids = f.result()
            if ids:
                all_ids.update(ids)
            if i % 50 == 0:
                print(f"ID采集进度: {i}/{len(futures)}，当前唯一ID数: {len(all_ids)}")

    seed_ids = fetch_seed_ids()
    all_ids.update(seed_ids)
    print(f"补种经典片ID数: {len(seed_ids)}")
    print(f"总唯一电影ID数: {len(all_ids)}")
    return all_ids


def main():
    if not API_KEY:
        raise RuntimeError("缺少 TMDB_API_KEY 环境变量，请先设置后重试。")

    start_time = time.time()
    genre_map = get_genre_mapping()

    print(f"启动高质量采集引擎，并发数：{MAX_WORKERS}")
    movie_ids = collect_all_movie_ids()

    all_movies_data = []
    all_cast_data = []
    all_crew_data = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(fetch_movie_detail, mid, genre_map) for mid in movie_ids]
        for i, f in enumerate(as_completed(futures), start=1):
            row = f.result()
            if row:
                all_movies_data.append(row["movie"])
                if row.get("cast"):
                    all_cast_data.extend(row["cast"])
                if row.get("crew"):
                    all_crew_data.extend(row["crew"])
            if i % 200 == 0:
                print(f"详情抓取进度: {i}/{len(futures)}，有效记录: {len(all_movies_data)}")

    print("\n采集完成，准备写入 MySQL...")
    conn = pymysql.connect(host="localhost", user="root", password=DB_PASSWORD, db="movie_db", charset="utf8mb4")
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS movie_cast (
                    id INT PRIMARY KEY AUTO_INCREMENT,
                    movie_id INT NOT NULL,
                    cast_id INT DEFAULT NULL,
                    name VARCHAR(255) NOT NULL,
                    character_name VARCHAR(255) DEFAULT '',
                    profile_path VARCHAR(255) DEFAULT '',
                    cast_order INT DEFAULT 0,
                    KEY idx_movie_cast_movie_id (movie_id),
                    KEY idx_movie_cast_order (cast_order)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS movie_crew (
                    id INT PRIMARY KEY AUTO_INCREMENT,
                    movie_id INT NOT NULL,
                    name VARCHAR(255) NOT NULL,
                    job VARCHAR(128) DEFAULT '',
                    department VARCHAR(128) DEFAULT '',
                    KEY idx_movie_crew_movie_id (movie_id),
                    KEY idx_movie_crew_job (job)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            cursor.execute("TRUNCATE TABLE movies")
            cursor.execute("TRUNCATE TABLE movie_cast")
            cursor.execute("TRUNCATE TABLE movie_crew")
            sql = """
                REPLACE INTO movies (id, title, overview, director, genres, poster_path, vote_average, release_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.executemany(sql, all_movies_data)

            if all_cast_data:
                cast_sql = """
                    INSERT INTO movie_cast (movie_id, cast_id, name, character_name, profile_path, cast_order)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """
                cursor.executemany(cast_sql, all_cast_data)

            if all_crew_data:
                crew_sql = """
                    INSERT INTO movie_crew (movie_id, name, job, department)
                    VALUES (%s, %s, %s, %s)
                """
                cursor.executemany(crew_sql, all_crew_data)

            conn.commit()
            print(f"成功写入高质量电影数据: {len(all_movies_data)} 条")
            print(f"成功写入演员数据: {len(all_cast_data)} 条")
            print(f"成功写入幕后数据: {len(all_crew_data)} 条")
    finally:
        conn.close()

    print(f"总耗时: {time.time() - start_time:.2f} 秒")


if __name__ == "__main__":
    main()