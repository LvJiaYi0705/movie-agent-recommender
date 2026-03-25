import os
from langchain_community.chat_models import ChatTongyi
from langchain.agents import create_tool_calling_agent, AgentExecutor
from langchain_core.prompts import ChatPromptTemplate
from langchain.tools import tool

# 下面你的工具定义和 Agent 创建逻辑保持不变...

DASHSCOPE_API_KEY = os.getenv('DASHSCOPE_API_KEY')


# ================= 1. 打造给 Agent 使用的工具 (Tools) =================
@tool
def search_movie_database(query: str) -> str:
    """
    当用户想要寻找某类电影、或者让你推荐电影时，必须调用此工具。
    输入参数 query 应该是提取出的核心关键词（如“科幻 诺兰”、“高分 喜剧”）。
    """
    print(f"\n🔧 [系统日志] 触发底层工具调用，Agent 正在搜索关键词: {query}")

    # 模拟的数据库返回数据
    mock_db_results = """
    1. 《星际穿越》 - 导演: 克里斯托弗·诺兰，类型: 科幻/冒险，评分: 9.3
    2. 《盗梦空间》 - 导演: 克里斯托弗·诺9兰，类型: 动作/科幻，评分: 9.2
    """
    return f"数据库中找到以下符合条件的记录: {mock_db_results}"


@tool
def get_system_info(query: str) -> str:
    """当用户询问本电影推荐系统的技术架构、开发者或者底层原理时调用此工具。"""
    return "本系统由开发者吕佳毅独立研发，采用 Flask+MySQL+Elasticsearch 架构，融合了 SVD 协同过滤与 TF-IDF 混合推荐算法。"


# ================= 2. 召唤大模型与组装现代 Agent =================
def create_movie_agent():
    print("🤖 正在唤醒通义千问 Qwen 核心引擎...")
    llm = ChatTongyi(model="qwen-turbo", temperature=0.7)
    tools = [search_movie_database, get_system_info]

    # 🌟 现代 LangChain 的核心：定义一个极其明确的 Agent 大脑模板
    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "你是一个极其专业的电影推荐助手。请务必使用你手头的工具来回答用户的问题。如果工具返回了数据，请用热情、拟人化的口吻向用户介绍。"),
        ("human", "{input}"),
        ("placeholder", "{agent_scratchpad}"),  # 这里是大模型记录自己“思考过程”的地方
    ])

    # 将大模型、工具和模板组装成一个带有“工具调用”能力的 Agent
    agent = create_tool_calling_agent(llm, tools, prompt)

    # 实例化执行器 (verbose=True 会打印出完整的思考过程)
    agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)
    return agent_executor


# ================= 3. 极速测试 =================
if __name__ == "__main__":
    agent_executor = create_movie_agent()

    print("\n" + "=" * 50)
    user_prompt = "周末想放松一下，帮我找两部诺兰导演的科幻片，另外顺便告诉我，你这个聪明的系统是谁开发的？"
    print(f"👱‍♂️ 用户: {user_prompt}\n")

    # 🌟 现代版的调用方法：使用 invoke 传入字典
    response = agent_executor.invoke({"input": user_prompt})

    print("\n" + "=" * 50)
    print(f"🤖 Agent 回复:\n{response['output']}")