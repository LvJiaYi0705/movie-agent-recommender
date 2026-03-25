import pymysql
import os
import random
import time

DB_PASSWORD = os.getenv('MYSQL_PASSWORD', '123456')


def generate_mock_ratings():
    print("🚀 开始生成模拟用户打分数据 (用于协同过滤算法训练)...")
    start_time = time.time()

    conn = pymysql.connect(host='localhost', user='root', password=DB_PASSWORD, db='movie_db', charset='utf8mb4')
    try:
        with conn.cursor() as cursor:
            # 1. 获取所有合法的电影 ID
            cursor.execute("SELECT id FROM movies")
            valid_movie_ids = [row[0] for row in cursor.fetchall()]

            if not valid_movie_ids:
                print("❌ 错误：电影库为空，请先运行爬虫！")
                return

            print(f"✅ 获取到 {len(valid_movie_ids)} 部有效电影，准备生成数据...")

            # 清空旧打分表
            cursor.execute("TRUNCATE TABLE user_ratings")

            # 2. 模拟 1000 个用户，总共生成约 10 万条打分
            num_users = 1000
            mock_data = []

            for user_id in range(1, num_users + 1):
                # 每个用户随机看 30 到 150 部电影
                num_movies_watched = random.randint(30, 150)
                # 随机抽取他看过的电影 ID
                watched_movies = random.sample(valid_movie_ids, num_movies_watched)

                for movie_id in watched_movies:
                    # 模拟打分：以 3.0-5.0 分为主（大部分人倾向于给看过的电影打及格分）
                    rating = round(random.uniform(2.5, 5.0), 1)
                    mock_data.append((user_id, movie_id, rating))

            print(f"📦 数据打包完成，共计 {len(mock_data)} 条评分记录，准备极限压入数据库...")

            # 3. 批量高效写入
            sql = "INSERT INTO user_ratings (user_id, movie_id, rating) VALUES (%s, %s, %s)"
            cursor.executemany(sql, mock_data)
            conn.commit()

            print(f"🎉 大功告成！成功写入 {len(mock_data)} 条用户行为数据！耗时: {time.time() - start_time:.2f} 秒")

    finally:
        conn.close()


if __name__ == "__main__":
    generate_mock_ratings()