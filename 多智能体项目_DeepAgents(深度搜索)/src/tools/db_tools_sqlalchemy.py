import os

from dotenv import load_dotenv
from langchain_core.tools import tool
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from api.monitor import monitor

load_dotenv()


def get_db_config():
    """Get database configuration from environment variables."""
    config = {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER"),
        "password": os.getenv("MYSQL_PASSWORD"),
        "database": os.getenv("MYSQL_DATABASE"),
        "charset": os.getenv("MYSQL_CHARSET", "utf8mb4"),
    }
    config = {k: v for k, v in config.items() if v is not None}

    required_keys = ["user", "password", "database"]
    missing_keys = [k for k in required_keys if k not in config]
    if missing_keys:
        raise ValueError(f"缺失数据库核心配置：{', '.join(missing_keys)}")

    return config


def build_engine():
    cfg = get_db_config()
    url = (
        f"mysql+mysqlconnector://{cfg['user']}:{cfg['password']}@"
        f"{cfg['host']}:{cfg['port']}/{cfg['database']}"
        f"?charset={cfg['charset']}"
    )
    return create_engine(url, pool_pre_ping=True, future=True)


def rows_to_csv(columns, rows):
    header_str = ",".join(columns)
    data_str = "\n".join(",".join(map(str, row)) for row in rows)
    if data_str:
        return f"{header_str}\n{data_str}"
    return f"{header_str}\n"


@tool
def list_sql_tables() -> str:
    """
    查询当前库中所有可用的表！
    作用：为了模型识别有哪些可用的表！方便进行后续的自定义sql查询
    :return: 有表： 可用的表有：表1,表2,表3....  没有表: 没有可用的表   出现异常：查询出现异常：异常信息
    """
    monitor.report_tool(tool_name="数据库表名查询工具：list_sql_tables", args={})

    try:
        engine = build_engine()
        with engine.connect() as conn:
            result = conn.execute(text("show tables"))
            tables = result.fetchall()
        if not tables:
            return "没有可用的表"
        table_names = [table[0] for table in tables]
        return f"可用的表有：{', '.join(table_names)}"
    except SQLAlchemyError as e:
        return f"查询出现异常：{str(e)}"


@tool
def get_table_data(table_name) -> str:
    """
    查询指定表名的数据！当前工具调用之前，必须先调用list_sql_tables完成表名的校验！
    此工具的作用：1.可以完成单表数据的查询 2. 可以为多表查询提供表结果信息（列名&数据格式）
    :param table_name: 表名
    :return: csv格式的数据（模拟表格数据格式）
             1.第一行是列信息，列之间使用,（英文的逗号）分割
             2.第二行开始是表数据，值之间也使用,(英文的逗号)分割
             3.行和行之间使用\n分割
             4.至多表数据查询100条
    """
    monitor.report_tool(tool_name="数据库表数据查询工具：get_table_data", args={"table_name": table_name})

    try:
        engine = build_engine()
        with engine.connect() as conn:
            result = conn.execute(text(f"select * from {table_name} limit 100"))
            columns = list(result.keys())
            rows = result.fetchall()
        if not columns:
            return f"数据表：{table_name}为空没有数据！"
        return rows_to_csv(columns, rows)
    except SQLAlchemyError as e:
        return f"查询出现异常：{str(e)}"


@tool
def execute_sql_query(query) -> str:
    """
    执行自定义查询sql语句！切记：执行之前，需要通过执行 list_sql_tables明确表名！执行get_table_data
    明确表结构和数据格式！
    :param query: 要执行的自定义sql语句
    :return: csv格式的数据（模拟表格数据格式）
             1.第一行是列信息，列之间使用,（英文的逗号）分割
             2.第二行开始是表数据，值之间也使用,(英文的逗号)分割
             3.行和行之间使用\n分割
             4.至多表数据查询100条
    """
    monitor.report_tool(tool_name="数据库表数据查询工具：execute_sql_query", args={"query": query})

    try:
        engine = build_engine()
        with engine.connect() as conn:
            result = conn.execute(text(query))
            columns = list(result.keys())
            rows = result.fetchall()
        if not columns:
            return f"执行自定义SQL语句查询没有结果，sql为：{query}！"
        return rows_to_csv(columns, rows)
    except SQLAlchemyError as e:
        return f"查询出现异常：{str(e)}"


if __name__ == "__main__":
    print(list_sql_tables.invoke({}))
    print(get_table_data.invoke({"table_name": "drugs"}))
    print(execute_sql_query.invoke({"query": "select * from drugs limit 1"}))

