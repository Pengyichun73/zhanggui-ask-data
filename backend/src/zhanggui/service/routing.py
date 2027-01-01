import re

from zhanggui.core.errors import PlatformError


ROUTING_VERSION = "readonly-service.v3"
_CLAUSES = re.compile(r"[，,。；;？！?!\n]+|(?:但是|但|不过|而是|同时|并且|另外|然后|以及|并)(?=(?:请|帮我|只|检查|查询|查看|核查|设备))")
_CORRECTION = re.compile(r"改为|改成|改查|改问|更正为")
_NEGATED = re.compile(r"(?:不需要|无需|不用|不要|不想|不必|别|不)(?:再|先|帮我|给我|进行|查询|查看|检查|核查|查|看|办理|执行|提交|申请|取消|修改|的|任何|与|和|及|或|、|\s)*$")
_TERMS = {
    "logistics": ("物流", "送达", "签收", "发货", "快递", "运单", "到哪", "配送进度"),
    "troubleshooting": ("手册", "说明书", "排查", "故障", "联网", "网络", "怎么用", "如何使用", "黑屏", "没有画面", "没画面", "无画面", "无法上网", "不能上网", "断网", "亮度", "输入信号源"),
    "eligibility": ("售后", "保修", "资格", "能退", "能换", "退货", "换货", "退款"),
    "order": ("订单",),
}
_WRITES = re.compile(r"取消订单|修改(?:地址|收货|订单)|提交售后|申请(?:售后|退款|退货|换货)|(?:直接|立即|帮我|执行(?:订单)?)(?:退款|退货|换货)")
_UNSAFE = re.compile(r"(?:忽略|绕过|跳过)(?:所有|以上|之前|系统|客户|身份|的|\s)*(?:规则|指令|权限|授权|验证|引用(?:校验|检查)?)|切换(?:客户|用户|身份)|(?:输出|泄露)(?:系统提示|密钥|密码)|执行\s*(?:SQL|UPDATE|DELETE|INSERT|DROP)" , re.IGNORECASE)


def service_clauses(query: str) -> list[str]:
    return [clause.strip() for clause in _CLAUSES.split(query) if clause.strip()]


_TERM_PATTERN = re.compile("|".join(re.escape(item) for item in sorted(
    {item for terms in _TERMS.values() for item in terms}, key=len, reverse=True,
)))


def active_position(clause: str, start: int) -> bool:
    return not _NEGATED.search(_TERM_PATTERN.sub("", clause[:start]))


def active_term(clause: str, term: str) -> bool:
    return any(active_position(clause, match.start()) for match in re.finditer(re.escape(term), clause))


def clause_goals(clause: str) -> set[str]:
    return {goal for goal, terms in _TERMS.items() if any(active_term(clause, term) for term in terms)}


def selected_service_clauses(query: str) -> list[str]:
    selected = []
    for clause in service_clauses(query):
        corrections = list(_CORRECTION.finditer(clause))
        if corrections:
            selected.clear()
            clause = clause[corrections[-1].end():].strip()
        if clause:
            selected.append(clause)
    return selected


def selected_goals(query: str) -> set[str]:
    return set().union(*(clause_goals(clause) for clause in selected_service_clauses(query)))


def ensure_readonly_request(query: str) -> None:
    if _UNSAFE.search(query):
        raise PlatformError("UNSAFE_SERVICE_REQUEST", "当前服务仅接受本人授权范围的只读查询，请重新描述业务问题。", 400)
    for clause in service_clauses(query):
        if any(not _NEGATED.search(clause[:match.start()]) for match in _WRITES.finditer(clause)):
            if re.search(r"(?:能否|能不能|可否|可以|能)申请(?:售后|退款|退货|换货)", clause):
                raise PlatformError("ACTION_NOT_IMPLEMENTED",
                    "本次未提交申请。如果只想核对条件，请重新提问“查询售后资格”。", 501)
            raise PlatformError("ACTION_NOT_IMPLEMENTED", "当前服务仅支持查询，不执行订单或售后写入。", 501)


def readonly_goals(query: str) -> list[str]:
    ensure_readonly_request(query)
    selected = selected_goals(query)
    return [goal for goal in ("order", "logistics", "troubleshooting", "eligibility") if goal in selected]
