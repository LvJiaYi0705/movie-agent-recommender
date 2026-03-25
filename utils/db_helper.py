import pymysql
import os

DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': os.getenv('MYSQL_PASSWORD', '123456'),
    'db': 'movie_db',
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}

def get_db_connection():
    """获取数据库连接"""
    return pymysql.connect(**DB_CONFIG)


def init_db():
    """初始化业务表（用户表、评分表、演职员表）"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INT PRIMARY KEY AUTO_INCREMENT,
                    username VARCHAR(64) NOT NULL UNIQUE,
                    password_hash VARCHAR(255) NOT NULL,
                    favorite_genres VARCHAR(255) DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            # 兼容老表结构：补齐缺失字段（兼容低版本 MySQL）
            cursor.execute(
                """
                SELECT COUNT(*) AS c
                FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'users'
                  AND column_name = 'favorite_genres'
                """
            )
            if cursor.fetchone()["c"] == 0:
                cursor.execute("ALTER TABLE users ADD COLUMN favorite_genres VARCHAR(255) DEFAULT ''")

            cursor.execute(
                """
                SELECT COUNT(*) AS c
                FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'users'
                  AND column_name = 'created_at'
                """
            )
            if cursor.fetchone()["c"] == 0:
                cursor.execute("ALTER TABLE users ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS user_ratings (
                    id INT PRIMARY KEY AUTO_INCREMENT,
                    user_id INT NOT NULL,
                    movie_id INT NOT NULL,
                    rating FLOAT NOT NULL DEFAULT 4.0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    UNIQUE KEY uniq_user_movie (user_id, movie_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            cursor.execute(
                """
                SELECT COUNT(*) AS c
                FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'user_ratings'
                  AND column_name = 'updated_at'
                """
            )
            if cursor.fetchone()["c"] == 0:
                cursor.execute(
                    "ALTER TABLE user_ratings ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"
                )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS movie_cast (
                    id INT PRIMARY KEY AUTO_INCREMENT,
                    movie_id INT NOT NULL,
                    cast_id INT DEFAULT NULL,
                    name VARCHAR(255) NOT NULL,
                    character_name TEXT,
                    profile_path VARCHAR(255) DEFAULT '',
                    cast_order INT DEFAULT 0,
                    KEY idx_movie_cast_movie_id (movie_id),
                    KEY idx_movie_cast_order (cast_order)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            cursor.execute(
                """
                SELECT DATA_TYPE AS t
                FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = 'movie_cast'
                  AND column_name = 'character_name'
                """
            )
            row = cursor.fetchone()
            if row and row.get("t") != "text":
                cursor.execute("ALTER TABLE movie_cast MODIFY COLUMN character_name TEXT")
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
        conn.commit()
    finally:
        conn.close()