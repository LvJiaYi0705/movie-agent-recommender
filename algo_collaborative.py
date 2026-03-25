import pandas as pd
import os
from sqlalchemy import create_engine
from surprise import Dataset, Reader, SVD
from surprise.model_selection import cross_validate


# 1. 连接数据库，加载用户行为日志
def load_user_ratings():
    print("正在从 MySQL 加载 10万+ 条用户打分行为数据...")
    db_password = os.getenv('MYSQL_PASSWORD', '你的真实数据库密码')  # 记得填你的密码
    engine_uri = f"mysql+pymysql://root:{db_password}@localhost/movie_db?charset=utf8mb4"
    engine = create_engine(engine_uri)

    # 获取用户的打分记录
    sql = "SELECT user_id, movie_id, rating FROM user_ratings"
    df = pd.read_sql(sql, engine)

    # 顺便获取一份电影字典，等下把算出来的 ID 翻译成片名
    movies_df = pd.read_sql("SELECT id, title FROM movies", engine)
    movie_dict = dict(zip(movies_df.id, movies_df.title))

    return df, movie_dict


# 2. 训练 SVD 协同过滤模型
def train_svd_model(df):
    print("正在构建隐语义模型 (Matrix Factorization)...")
    # Surprise 要求明确指出打分的范围，咱们是 1.0 到 5.0
    reader = Reader(rating_scale=(1.0, 5.0))
    # 将 Pandas DataFrame 转化为 Surprise 专用的超高效率数据集
    data = Dataset.load_from_df(df[['user_id', 'movie_id', 'rating']], reader)

    # 使用包含 10万条数据的全量数据集进行训练
    trainset = data.build_full_trainset()

    # 实例化 SVD 算法 (企业级标配)
    algo = SVD(n_factors=100, n_epochs=20, lr_all=0.005, reg_all=0.02)

    print("⚡ 模型开始训练，这可能需要几秒钟...")
    algo.fit(trainset)
    print("✅ SVD 模型训练完成！")

    return algo, trainset


# 3. 为特定用户生成个性化推荐
def get_cf_recommendations(user_id, algo, trainset, movie_dict, top_n=10):
    # 1. 找出这个用户已经看过的电影内部 ID
    try:
        inner_user_id = trainset.to_inner_uid(user_id)
        user_watched_inner_ids = set([j for (j, _) in trainset.ur[inner_user_id]])
    except ValueError:
        return f"警告：用户 {user_id} 是新用户 (冷启动)，CF 算法无法处理！"

    # 2. 遍历库里所有的电影，把没看过的挑出来
    predictions = []
    for inner_item_id in trainset.all_items():
        if inner_item_id not in user_watched_inner_ids:
            # 把它转换回数据库里的真实 movie_id
            real_movie_id = trainset.to_raw_iid(inner_item_id)
            # 核心：让 AI 预测这个用户会对这部没看过的电影打多少分！
            predicted_rating = algo.predict(user_id, real_movie_id).est
            predictions.append((real_movie_id, predicted_rating))

    # 3. 根据 AI 预测的打分，从高到低排序
    predictions.sort(key=lambda x: x[1], reverse=True)

    # 4. 提取 Top N 结果并翻译成电影名
    top_recommendations = []
    for movie_id, estimated_rating in predictions[:top_n]:
        title = movie_dict.get(movie_id, "未知电影")
        top_recommendations.append(f"《{title}》 (AI 预测打分: {estimated_rating:.2f}分)")

    return top_recommendations


# ================= 测试执行 =================
if __name__ == "__main__":
    # 1. 加载数据
    ratings_df, movie_mapping = load_user_ratings()

    # 2. 训练模型
    svd_model, full_trainset = train_svd_model(ratings_df)

    # 3. 抽查测试：预测 88 号用户的口味
    TEST_USER_ID = 88
    print(f"\n✨ 基于群体智慧的协同过滤，为 【用户 {TEST_USER_ID}】 专属推荐：")
    print("-" * 50)

    recs = get_cf_recommendations(TEST_USER_ID, svd_model, full_trainset, movie_mapping)
    if isinstance(recs, str):
        print(recs)
    else:
        for r in recs:
            print(r)