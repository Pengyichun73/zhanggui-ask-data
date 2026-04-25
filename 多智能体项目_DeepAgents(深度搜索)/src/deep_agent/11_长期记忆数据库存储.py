from deepagents import create_deep_agent
from deepagents.backends import StoreBackend, StateBackend,FilesystemBackend,CompositeBackend
from langgraph.store.memory import InMemoryStore
from dotenv import load_dotenv, find_dotenv
from langgraph.config import get_config
from langchain.chat_models import init_chat_model
import os
load_dotenv(find_dotenv())

# 生产环境建议使用 RedisStore: from langgraph.store.redis import RedisStore



# 2. 配置 Store 后端
llm = init_chat_model(
    model=os.getenv("LLM_QWEN"),
    model_provider="openai"
)

# 1. 准备 Store (模拟数据库)
# InMemoryStore 是轻量级内存存储，重启后数据丢失。
# 最终存储的位置 内存行的k = v 使用langgraph自带的！ 也可以切换成其他的！（redis...）
store = InMemoryStore()

# 3. 创建deepagents执行StoreBackEnd 具体的存储store = InMemoryStore()
def namespace_factory(rt):
    thread_id = None
    if rt is not None and getattr(rt, "execution_info", None):
        thread_id = rt.execution_info.thread_id
    if not thread_id:
        try:
            cfg = get_config()
            thread_id = cfg.get("configurable", {}).get("thread_id")
        except Exception:
            thread_id = None
    return ("filesystem", thread_id or "default")

main_agent = create_deep_agent(
    model=llm,
    store=store, # 具体的存储位置  key (user_profile.txt) = value (重要信息)
    backend=StoreBackend(store=store, namespace=namespace_factory), # 开启了k=v 库存储
    system_prompt="""
    你要把用户的重要信息保存到user_profile.txt文件中！
    获取用户信息可以读取user_profile.txt文件！
    注意：不同thread_id的数据必须隔离，请在各自的命名空间内读写。
    """
)

# 4. 演示跨会话 跨线程进行长期记忆
config_a  = {
    "configurable":{
        "thread_id":"a"
    }
}
config_b  = {
    "configurable":{
        "thread_id":"b"
    }
}

def get_store_namespace(config):
    thread_id = config["configurable"]["thread_id"]
    return ("filesystem", thread_id)

#第一遍执行 -》 存储一些重要信息
result_a = main_agent.invoke(
    {
        "messages":[
            {"role":"user","content":"我是大风哥，我今年19岁！"}
        ]
    },
    config=config_a
)

print(f"第一次回复结果：{result_a['messages'][-1].content}")

print(f"读取store保存的用户信息！！")
# store -> namespace命令空间（库） filesystem/{thread_id}  -》 key  user_profile.txt | value  重要信息
namespace_a = get_store_namespace(config_a)
items = store.search(namespace_a)
for item in items:
    print(f"namespace = {namespace_a}")
    print(f"key = {item.key}")
    print(f"value = {item.value}")

#第二遍执行 -》 读取一些重要信息

result_b = main_agent.invoke(
    {
        "messages":[
            {"role":"user","content":"我叫啥和我的年龄！"}
        ]
    },
    config=config_b
)

print(f"第一次回复结果：{result_b['messages'][-1].content}")

print(f"读取store保存的用户信息（thread_id=b）！！")
namespace_b = get_store_namespace(config_b)
items = store.search(namespace_b)
for item in items:
    print(f"namespace = {namespace_b}")
    print(f"key = {item.key}")
    print(f"value = {item.value}")