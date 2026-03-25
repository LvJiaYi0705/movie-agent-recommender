import pymysql
import os
import time
from elasticsearch import Elasticsearch, helpers

# ================= 1. 配置参数 =================
DB_PASSWORD = os.getenv('MYSQL_PASSWORD', '123456')
ES_HOST = "http://localhost:9200"
INDEX_NAME = "movies"


# ================= 2. 连接服务 =================
def get_mysql_data():
    print("📦 正在从 MySQL 提取极品电影数据...")
    conn = pymysql.connect(host='localhost', user='root', password=DB_PASSWORD, db='movie_db', charset='utf8mb4',
                           cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cursor:
            # 提取所有我们需要被搜索的字段
            sql = "SELECT id, title, overview, director, genres, poster_path, vote_average, release_date FROM movies"
            cursor.execute(sql)
            return cursor.fetchall()
    finally:
        conn.close()


def init_es_index(es_client):
    """初始化 ES 倒排索引库 (Index)"""
    print(f"⚙️ 正在检查并重置 Elasticsearch 索引: {INDEX_NAME}...")
    # 如果旧索引存在，先把它删掉，保证数据干净
    if es_client.indices.exists(index=INDEX_NAME):
        es_client.indices.delete(index=INDEX_NAME)

    # 定义 Mapping (告诉 ES 这些字段是什么类型，该怎么分词)
    mapping = {
        "mappings": {
            "properties": {
                "title": {"type": "text", "analyzer": "standard"},  # 电影名：全文检索
                "overview": {"type": "text", "analyzer": "standard"},  # 简介：全文检索
                "director": {"type": "keyword"},  # 导演：精准匹配
                "genres": {"type": "text", "analyzer": "standard"},  # 类型：全文检索
                "vote_average": {"type": "float"},  # 评分：可用于范围过滤
                "release_date": {"type": "date"}  # 日期：可用于时间线排序
            }
        }
    }
    es_client.indices.create(index=INDEX_NAME, body=mapping)
    print("✅ 索引结构 (Mapping) 创建成功！")


# ================= 3. 高并发批量写入 =================
def sync_data():
    start_time = time.time()

    # 1. 拿数据
    mysql_data = get_mysql_data()
    if not mysql_data:
        print("⚠️ MySQL 中没有数据！")
        return

    # 2. 连 ES (这里假设你本地装的是没加密码的开发版 ES，如果有密码需要加上 basic_auth)
    es = Elasticsearch(ES_HOST)
    if not es.ping():
        print("❌ 致命错误：无法连接到 Elasticsearch，请检查 http://localhost:9200 是否已启动！")
        return

    init_es_index(es)

    # 3. 数据格式转换 (把 MySQL 格式转成 ES 批量写入需要的动作格式)
    print("🚀 开始将数据转化为 ES 动作流...")
    actions = []
    for row in mysql_data:
        action = {
            "_index": INDEX_NAME,
            "_id": row["id"],  # 保证 ES 的文档 ID 和 MySQL 主键严格一致！
            "_source": {
                "title": row["title"],
                "overview": row["overview"],
                "director": row["director"],
                "genres": row["genres"],
                "poster_path": row["poster_path"],
                "vote_average": row["vote_average"],
                "release_date": str(row["release_date"]) if row["release_date"] else "1970-01-01"
            }
        }
        actions.append(action)

    # 4. 极限写入 (Bulk Insert)
    print(f"🔥 正在向 Elasticsearch 引擎极限灌入 {len(actions)} 条数据...")
    success, failed = helpers.bulk(es, actions)

    print(f"🎉 同步大功告成！")
    print(f"📊 成功写入: {success} 条 | 失败: {failed} 条")
    print(f"⏱️ 总耗时: {time.time() - start_time:.2f} 秒")


if __name__ == "__main__":
    sync_data()