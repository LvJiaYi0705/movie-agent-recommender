import argparse
from datetime import datetime
import pymysql


DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "123456",
    "db": "movie_db",
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
}


SUSPICIOUS_TITLE_REGEX = r"(?i)(camrip|hdcam|hd-?ts|ts版|枪版|test)"


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def query_count(cursor, where_sql, params=None):
    sql = f"SELECT COUNT(*) AS c FROM movies WHERE {where_sql}"
    cursor.execute(sql, params or ())
    return cursor.fetchone()["c"]


def print_quality_report(cursor, title):
    cursor.execute("SELECT COUNT(*) AS c FROM movies")
    total = cursor.fetchone()["c"]
    bad_title = query_count(cursor, "title LIKE %s", ("%�%",))
    bad_director = query_count(cursor, "director LIKE %s", ("%�%",))
    unknown_director = query_count(cursor, "director IS NULL OR TRIM(director)='' OR director='未知导演'")
    invalid_score = query_count(cursor, "vote_average IS NULL OR vote_average <= 0 OR vote_average > 10")
    suspicious_title = query_count(cursor, "title REGEXP %s", (SUSPICIOUS_TITLE_REGEX,))
    short_overview = query_count(cursor, "overview IS NULL OR CHAR_LENGTH(TRIM(overview)) < 10")
    bad_date = query_count(cursor, "release_date IS NULL OR release_date='1970-01-01'")

    print(f"\n=== {title} ===")
    print(f"总电影数: {total}")
    print(f"乱码标题: {bad_title}")
    print(f"乱码导演: {bad_director}")
    print(f"未知导演: {unknown_director}")
    print(f"异常评分(<=0 或 >10): {invalid_score}")
    print(f"可疑标题(枪版/测试): {suspicious_title}")
    print(f"简介过短(<10): {short_overview}")
    print(f"异常上映日期(NULL/1970): {bad_date}")


def apply_cleaning(conn):
    with conn.cursor() as cursor:
        backup_name = f"movies_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        cursor.execute(f"CREATE TABLE {backup_name} AS SELECT * FROM movies")
        print(f"已创建备份表: {backup_name}")

        # 1) 清理明显脏数据
        cursor.execute("DELETE FROM movies WHERE title LIKE '%�%' OR director LIKE '%�%'")
        print(f"删除乱码记录: {cursor.rowcount}")

        cursor.execute(
            "DELETE FROM movies WHERE director IS NULL OR TRIM(director)='' OR director='未知导演'"
        )
        print(f"删除未知导演记录: {cursor.rowcount}")

        cursor.execute("DELETE FROM movies WHERE vote_average IS NULL OR vote_average <= 0 OR vote_average > 10")
        print(f"删除异常评分记录: {cursor.rowcount}")

        cursor.execute("DELETE FROM movies WHERE title REGEXP %s", (SUSPICIOUS_TITLE_REGEX,))
        print(f"删除可疑标题记录: {cursor.rowcount}")

        cursor.execute("DELETE FROM movies WHERE release_date IS NULL OR release_date='1970-01-01'")
        print(f"删除异常日期记录: {cursor.rowcount}")

        cursor.execute("DELETE FROM movies WHERE overview IS NULL OR CHAR_LENGTH(TRIM(overview)) < 10")
        print(f"删除简介过短记录: {cursor.rowcount}")

        # 2) 规范化空白字符
        cursor.execute(
            """
            UPDATE movies
            SET
                title = TRIM(REPLACE(REPLACE(title, '\n', ' '), '\r', ' ')),
                director = TRIM(REPLACE(REPLACE(director, '\n', ' '), '\r', ' ')),
                genres = TRIM(REPLACE(REPLACE(genres, '\n', ' '), '\r', ' ')),
                overview = TRIM(REPLACE(REPLACE(overview, '\n', ' '), '\r', ' '))
            """
        )
        print(f"已规范化字段空白: {cursor.rowcount}")

        # 3) 去重：同 title + director + release_date 保留评分更高者，评分相同保留 id 更小者
        cursor.execute(
            """
            DELETE m1
            FROM movies m1
            JOIN movies m2
              ON m1.title = m2.title
             AND m1.director = m2.director
             AND m1.release_date = m2.release_date
             AND (
                   m1.vote_average < m2.vote_average
                   OR (m1.vote_average = m2.vote_average AND m1.id > m2.id)
                 )
            """
        )
        print(f"去重删除记录: {cursor.rowcount}")

    conn.commit()


def dry_run(conn):
    with conn.cursor() as cursor:
        print_quality_report(cursor, "清洗前质量报告")

        # 估算潜在重复
        cursor.execute(
            """
            SELECT COALESCE(SUM(cnt - 1), 0) AS dup_count
            FROM (
                SELECT COUNT(*) AS cnt
                FROM movies
                GROUP BY title, director, release_date
                HAVING COUNT(*) > 1
            ) t
            """
        )
        dup_count = cursor.fetchone()["dup_count"]
        print(f"潜在重复记录数: {dup_count}")


def show_after(conn):
    with conn.cursor() as cursor:
        print_quality_report(cursor, "清洗后质量报告")
        cursor.execute(
            "SELECT title, director, vote_average, release_date FROM movies ORDER BY vote_average DESC LIMIT 10"
        )
        top = cursor.fetchall()
        print("\n清洗后 Top10 示例:")
        for row in top:
            print(f"- {row['title']} | {row['director']} | {row['vote_average']} | {row['release_date']}")


def main():
    parser = argparse.ArgumentParser(description="电影数据清洗流水线")
    parser.add_argument("--apply", action="store_true", help="执行清洗并落库；不加则仅预览")
    args = parser.parse_args()

    conn = get_conn()
    try:
        dry_run(conn)
        if args.apply:
            print("\n开始执行清洗...")
            apply_cleaning(conn)
            show_after(conn)
        else:
            print("\n当前是 dry-run。确认后执行: python clean_data_pipeline.py --apply")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
