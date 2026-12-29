"""问数提示词（统一由 backend/resources/prompts/analytics/ 加载）。"""

from zhanggui.core.prompts import load_prompt

EXTEND_KEYWORDS = load_prompt("analytics/extend_keywords")
EXTEND_KEYWORDS_METRIC = load_prompt("analytics/extend_keywords_metric")
EXTEND_KEYWORDS_VALUE = load_prompt("analytics/extend_keywords_value")
FILTER_TABLE = load_prompt("analytics/filter_table")
FILTER_METRIC = load_prompt("analytics/filter_metric")
GENERATE_SQL = load_prompt("analytics/generate_sql")
CORRECT_SQL = load_prompt("analytics/correct_sql")
