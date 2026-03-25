import pandas as pd
import pymysql
import os
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# 1. 连接数据库获取数据
def load_movie_features():
    print("正在从 MySQL 加载电影特征数据...")
    db_password = os.getenv('MYSQL_PASSWORD', '123456')
    conn = pymysql.connect(host='localhost', user='root', password=db_password, db='movie_db', charset='utf8mb4')

    # 只需要 id, title, director, genres 这四个特征字段
    sql = "SELECT id, title, director, genres FROM movies"
    df = pd.read_sql(sql, conn)
    conn.close()
    return df


# 2. 构建特征工程引擎
def build_similarity_matrix(df):
    print("正在进行特征抽取与向量化计算...")

    # 填补可能存在的极少数空值，防止报错
    df['director'] = df['director'].fillna('')
    df['genres'] = df['genres'].fillna('')

    # 核心特征重组：把导演的权重人为放大！
    # 假设用户喜欢诺兰，那不仅类型要匹配，导演一样的话相似度应该猛增。
    # 把导演名字重复拼接 3 次，增加它在 TF-IDF 里的词频权重
    df['combined_features'] = df['genres'] + " " + (df['director'].astype(str).str.replace(' ', '') + " ") * 3

    # 实例化 TF-IDF 向量化器
    tfidf = TfidfVectorizer(stop_words='english')

    # 将文本特征转化为高维稀疏矩阵
    tfidf_matrix = tfidf.fit_transform(df['combined_features'])

    # 计算所有电影两两之间的余弦相似度矩阵
    # 这是一个 5000 x 5000 的庞大矩阵！
    cosine_sim = cosine_similarity(tfidf_matrix, tfidf_matrix)
    print("矩阵计算完成！")

    return cosine_sim


# 3. 推荐预测函数
def get_content_recommendations(movie_title, df, cosine_sim, top_n=5):
    # 建立一个标题到索引的映射字典，方便反查
    indices = pd.Series(df.index, index=df['title']).drop_duplicates()

    if movie_title not in indices:
        return f"库中未找到电影: {movie_title}"

    # 获取该电影在矩阵中的行索引
    idx = indices[movie_title]

    # 获取该电影与所有其他电影的相似度得分列表
    sim_scores = list(enumerate(cosine_sim[idx]))

    # 根据相似度得分进行降序排序 (得分最高的排前面)
    sim_scores = sorted(sim_scores, key=lambda x: x[1], reverse=True)

    # 截取前 Top N 个（排除掉自己，所以从 1 开始取）
    top_movie_indices = [i[0] for i in sim_scores[1:top_n + 1]]

    # 返回对应的电影标题和导演信息
    return df[['title', 'director', 'genres']].iloc[top_movie_indices]


# ================= 测试执行 =================
if __name__ == "__main__":
    # 1. 加载数据
    movies_df = load_movie_features()

    # 2. 训练相似度矩阵
    sim_matrix = build_similarity_matrix(movies_df)

    # 3. 进行极速推荐测试！
    test_movie = "星际穿越"  # 你可以换成任何库里有的电影名
    print(f"\n 因为你看过《{test_movie}》，AI 根据导演和类型特征为你推荐：")
    print("-" * 50)

    recommendations = get_content_recommendations(test_movie, movies_df, sim_matrix)
    print(recommendations.to_string(index=False))