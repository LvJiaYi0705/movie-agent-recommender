import pandas as pd
import os
import numpy as np
from sqlalchemy import create_engine
from surprise import Dataset, Reader, SVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ================= 1. 数据与模型双重加载 =================
def load_and_train_all():
    print("🚀 [系统启动] 正在加载全局双塔推荐引擎...")
    db_password = os.getenv('MYSQL_PASSWORD', '123456')  # 记得填你的密码
    engine_uri = f"mysql+pymysql://root:{db_password}@localhost/movie_db?charset=utf8mb4"
    engine = create_engine(engine_uri)

    # 加载电影元数据 (用于 CBF)
    movies_df = pd.read_sql("SELECT id, title, director, genres, vote_average FROM movies", engine)
    movies_df['director'] = movies_df['director'].fillna('')
    movies_df['genres'] = movies_df['genres'].fillna('')
    movies_df['combined_features'] = movies_df['genres'] + " " + (
                movies_df['director'].astype(str).str.replace(' ', '') + " ") * 3

    # 训练 CBF 矩阵
    tfidf = TfidfVectorizer(stop_words='english')
    tfidf_matrix = tfidf.fit_transform(movies_df['combined_features'])
    cosine_sim_matrix = cosine_similarity(tfidf_matrix, tfidf_matrix)

    # 加载用户行为数据 (用于 CF)
    ratings_df = pd.read_sql("SELECT user_id, movie_id, rating FROM user_ratings", engine)

    # 训练 CF SVD 模型
    reader = Reader(rating_scale=(1.0, 5.0))
    data = Dataset.load_from_df(ratings_df[['user_id', 'movie_id', 'rating']], reader)
    trainset = data.build_full_trainset()
    algo_svd = SVD(n_factors=50, n_epochs=20)
    algo_svd.fit(trainset)

    print("✅ [系统启动] CBF 特征矩阵与 CF 隐语义模型均已就绪！")
    return movies_df, cosine_sim_matrix, ratings_df, algo_svd, trainset


# ================= 2. 混合推荐核心算法 =================
def get_hybrid_recommendations(user_id, movies_df, cosine_sim_matrix, ratings_df, algo_svd, trainset, alpha=0.7,
                               top_n=10):
    """
    alpha: CF 算法的权重 (0.7 代表 70% 听 CF 的，30% 听 CBF 的)
    """
    # 建立电影 ID 到索引的映射表
    id_to_index = pd.Series(movies_df.index, index=movies_df['id']).to_dict()

    # 1. 探针：检查用户历史
    user_history = ratings_df[ratings_df['user_id'] == user_id]

    # 🚨 冷启动防御机制：纯新用户，强制降级为热门推荐！
    if user_history.empty:
        print(f"\n⚠️ 触发冷启动防御：用户 {user_id} 无行为数据，自动降级为全局热门推荐...")
        top_movies = movies_df.sort_values(by='vote_average', ascending=False).head(top_n)
        return top_movies[['title', 'director', 'genres']]

    # 2. 找出该用户最爱的电影（打分最高的那部），作为 CBF 的锚点
    favorite_movie_id = user_history.sort_values(by='rating', ascending=False).iloc[0]['movie_id']
    favorite_title = movies_df[movies_df['id'] == favorite_movie_id]['title'].values[0]
    print(f"\n🔍 探针锁定：用户 {user_id} 的历史最爱影片是 《{favorite_title}》")

    if favorite_movie_id not in id_to_index:
        return "锚点电影缺失，无法推荐"
    fav_idx = id_to_index[favorite_movie_id]

    # 获取用户看过的电影集合，等下推荐时要避开
    watched_movie_ids = set(user_history['movie_id'].tolist())

    hybrid_scores = []

    # 3. 遍历全库进行双塔打分与加权融合
    for idx, row in movies_df.iterrows():
        movie_id = row['id']
        title = row['title']

        # 过滤掉已经看过的电影
        if movie_id in watched_movie_ids:
            continue

        # --- 引擎 A (CF): 获取预测打分并归一化到 0-1 ---
        cf_pred = algo_svd.predict(user_id, movie_id).est
        cf_score_norm = (cf_pred - 1.0) / 4.0  # 1-5分映射到 0-1

        # --- 引擎 B (CBF): 获取该片与他最爱影片的特征相似度 ---
        cbf_score = cosine_sim_matrix[fav_idx][idx]

        # --- 🌟 终极加权公式 ---
        final_score = (alpha * cf_score_norm) + ((1 - alpha) * cbf_score)

        hybrid_scores.append({
            'title': title,
            'director': row['director'],
            'cf_norm': cf_score_norm,
            'cbf_score': cbf_score,
            'final_score': final_score
        })

    # 4. 根据最终混合得分降序排序，截取 Top N
    hybrid_scores.sort(key=lambda x: x['final_score'], reverse=True)

    print("-" * 60)
    print(f"🏆 综合 CF(权重{alpha}) 与 CBF(权重{1 - alpha}) 的混合推荐结果：")

    # 转化为 DataFrame 方便漂亮地打印出来
    result_df = pd.DataFrame(hybrid_scores[:top_n])
    # 截取我们需要展示的列
    return result_df[['title', 'director', 'final_score', 'cf_norm', 'cbf_score']]


# ================= 3. 测试执行 =================
if __name__ == "__main__":
    movies, sim_matrix, ratings, svd, train_set = load_and_train_all()

    # 正常老用户测试 (假设 88 号用户)
    recs = get_hybrid_recommendations(88, movies, sim_matrix, ratings, svd, train_set, alpha=0.7)
    print(recs.to_string(index=False))

    print("\n" + "=" * 60)

    # 极端冷启动测试 (故意传一个绝对不存在的 999999 号用户)
    cold_recs = get_hybrid_recommendations(999999, movies, sim_matrix, ratings, svd, train_set)
    print(cold_recs.to_string(index=False))