"""Evidence-based activity review. No personal profile or statistical odds."""
import re
from datetime import date, datetime

REVIEW_VERSION = 1
DEFAULT_REVIEW = {"min_quota": 5, "include_unknown_quota": True}
OPPORTUNITIES = {"较高": 0, "一般": 1, "待评估": 2, "较低": 3}

# A date must be tied to application/registration, not article publication,
# shipping, judging, report submission, or a prize announcement.
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
D = rf"(?:20\d{{2}}\s*[年./-]\s*\d{{1,2}}\s*[月./-]\s*\d{{1,2}}\s*日?|{MONTH}\s+\d{{1,2}},?\s+20\d{{2}}|\d{{1,2}}\s+{MONTH}\s+20\d{{2}})"
MD = r"\d{1,2}\s*月\s*\d{1,2}\s*日"
APPLY = r"(?:报名|申请|申领|登记|招募|registration|application)"
SEP = r"\s*(?:为|是|at)?\s*[:：]?\s*"
RANGE = r"\s*(?:至|到|~|～|—|–|－|-)\s*"
DATE_PATTERNS = [
    re.compile(rf"{APPLY}\s*(?:的)?(?:截止(?:时间|日期|日)?|截至|deadline|ends?)(?:于|至|到)?{SEP}(?P<end>{D})", re.I),
    re.compile(rf"{APPLY}(?:时间|日期|周期|期间|开放时间)?{SEP}(?P<start>{D}){RANGE}(?P<end>{D}|{MD})", re.I),
    re.compile(rf"(?P<end>{D})\s*(?:\d{{1,2}}:\d{{2}})?\s*(?:为|前|之前)?\s*(?:截止|结束){APPLY}", re.I),
    re.compile(rf"(?:截至|截止到|截止至)\s*(?P<end>{D})\s*(?:前|之前)?\s*(?:均可|可以|可){APPLY}", re.I),
    re.compile(rf"{APPLY}(?:时间|日期)?{SEP}(?:截至|截止至|截止到|即日起至|即日起到)\s*(?P<end>{D})", re.I),
    re.compile(rf"{APPLY}(?:时间|日期)?{SEP}(?P<end>{D})\s*(?:截止|前截止|前报名|前申请)", re.I),
    re.compile(rf"(?:截止|截至){APPLY}(?:时间|日期|日)?{SEP}(?P<end>{D})", re.I),
]
CLOSED = re.compile(r"(?:报名|申请|申领|招募)(?:通道|入口|活动|阶段)?(?:现已|已经|早已|已)(?:截止|结束|关闭|满额|停止)|(?:本次|本期)?活动(?:现已|已经|早已|已)(?:结束|截止|关闭)|(?:报名|申请|招募)(?:人数)?(?:名额)?已满|(?:试用|申领)名额(?:已经|已)领完")
# Qualify explicit slot counts. Exclude per-person quantities, registrations,
# product quantities, prices and model numbers.
N = r"(?:[1-9]\d{0,4}|[一二两三四五六七八九十百千零〇]{1,6})"
QUOTA_PATTERNS = [
    re.compile(rf"(?:试用|申请|申领|测评|体验|招募|活动)?名额(?:数量|总数|共计|共|为|有|仅|只有|限|最多)?\s*[:：]?\s*(?P<n>{N})(?![\d])\s*(?:个|名|位|人|份)?"),
    re.compile(rf"(?<![\d.a-zA-Z])(?P<n>{N})\s*(?:个|名|位|份)\s*(?:试用|申请|申领|测评|体验|招募|活动)?名额"),
    re.compile(rf"(?:计划|拟|将|公开|本次|共|限量)?(?:招募|招收|征集|选出|选取|遴选)\s*(?P<n>{N})\s*(?:名|位|人)(?:试用者|测评者|用户|体验官|工程师|参与者|体验者)?"),
    re.compile(r"(?<![\d.])(?P<n>[1-9]\d{0,4})\s+(?:trial|application|review|testing)\s+slots?\b",re.I),
]
QUOTA_RANGE = [
    re.compile(rf"(?:试用|申请|申领|测评|体验)?名额(?:数量|共|为)?{SEP}(?P<lo>{N}){RANGE}(?P<hi>{N})(?:个|名|人|位|份)?"),
    re.compile(rf"(?P<lo>{N}){RANGE}(?P<hi>{N})\s*(?:个|名|位|份)?\s*(?:试用|申请|申领|测评|体验)?名额"),
    re.compile(rf"招募\s*(?P<lo>{N}){RANGE}(?P<hi>{N})\s*(?:名|位|人)"),
    re.compile(rf"名额(?:上限|最多){SEP}(?P<hi>{N})(?:个|名|人|位|份)?"),
    re.compile(rf"(?:最多|不超过)\s*(?P<hi>{N})\s*(?:个|名|位|份)?\s*(?:试用|申请|申领)?名额"),
]
UNLIMITED = re.compile(r"(?:试用|申请|申领|活动)?名额(?:数量)?\s*[:：]?\s*(?:不限|不设上限|无限制)")
RESTRICTIVE = re.compile(r"(?:仅限|只限|必须具备|必须拥有|必须是|需具备|要求具备|需提供资质|企业用户专享|限企业|仅面向)[^。；;！!？?]{1,52}")
WORK = re.compile(r"(?:需|须|必须|要求)(?:提交|撰写|完成|发布|提供)[^。；;！!？?]{0,32}(?:报告|测评|设计方案|项目方案|作品|开发计划|视频)")
LOTTERY = re.compile(r"(?:随机抽取|随机抽选|抽奖|摇号|随机选出)")
APPROVAL = re.compile(r"(?:审核通过|通过审核|择优|评审|筛选申请|审核申请|申请审核|审核后|根据申请.{0,12}选)")
EASY = re.compile(r"(?:先到先得|无需审核|无须审核|不限(?:身份|专业|经验|学历)|零门槛|人人可申请|任何人均可申请|仅需(?:报名|填写申请表)|直接领取|申请即送|first come,? first served|no approval required)",re.I)


def review_policy(config=None):
    policy=(config or {}).get("review",{})
    if not isinstance(policy,dict):
        raise ValueError("活动审核配置无效")
    policy=DEFAULT_REVIEW | policy
    if (type(policy.get("min_quota")) is not int or not 1<=policy["min_quota"]<=10000
            or type(policy.get("include_unknown_quota")) is not bool):
        raise ValueError("最低名额须为 1–10000 的整数")
    return {key:policy[key] for key in DEFAULT_REVIEW}


def as_date(value, start=None):
    if not isinstance(value,str):
        return None
    if re.search(r"[A-Za-z]",value):
        for fmt in ("%B %d %Y","%b %d %Y","%d %B %Y","%d %b %Y"):
            try: return datetime.strptime(value.replace(",",""),fmt).date()
            except ValueError: pass
        return None
    nums=re.findall(r"\d+",value)
    try:
        if len(nums)==3:
            return date(*map(int,nums))
        if len(nums)==2 and start:
            end=date(start.year,*map(int,nums))
            # A range crossing New Year without explicit year is ambiguous.
            return end if end>=start else None
    except ValueError:
        pass
    return None


def cutoff(source):
    candidates=[]
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(source):
            start=as_date(match.groupdict().get("start"))
            end=as_date(match.group("end"),start)
            if end and (not start or end>=start):
                candidates.append((end,match.group(0)))
    # The later explicit date may describe an extension. Do not prune based
    # on an older cutoff when a newer evidenced cutoff exists.
    if not candidates:
        return "", ""
    end,evidence=max(candidates,key=lambda x:x[0])
    return end.isoformat(), evidence[:220]


def closed_evidence(source):
    for m in CLOSED.finditer(source):
        # Avoid quoted hypothetical/negative statements.
        prefix=source[max(0,m.start()-8):m.start()]
        suffix=source[m.end():m.end()+3]
        if re.search(r"(?:如果|若|是否|并非|不是|尚未|未|不)$",prefix) or suffix.startswith(("吗","？","?")):
            continue
        return m.group(0)
    return ""


def number(text):
    if text.isdigit(): return int(text)
    digits={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"零":0,"〇":0}
    units={"十":10,"百":100,"千":1000}
    total=0;val=0;last=10000
    for c in text:
        if c in digits:
            if val: return None  # ambiguous digit string
            val=digits[c]
        elif c in units and units[c]<last:
            total+=(val or 1)*units[c];val=0;last=units[c]
        else: return None
    return total+val or None


def quota_info(source):
    found=[]
    bounds=[]
    for pattern in QUOTA_RANGE:
        for m in pattern.finditer(source):
            lo=number(m.groupdict()["lo"]) if m.groupdict().get("lo") else None
            hi=number(m.group("hi"))
            if hi and (lo is None or lo<=hi): bounds.append((lo,hi,m.group(0)))
    for pattern in QUOTA_PATTERNS:
        for m in pattern.finditer(source):
            n=number(m.group("n"))
            before=source[max(0,m.start()-10):m.start()]
            after=source[m.end("n"):m.end("n")+8]
            # Not per-person, remaining, approximate, range, min or max.
            if (not n or n>100000 or re.search(r"(?:(?:每人|每位|每款|每组|每个)[^，。；;]{0,3}|剩余|还剩|至少|不少于|约|预计|不超过|最多|已报名|已有|已获|原有)\s*$",before)
                    or re.search(r"(?:最多|预计|至少|剩余|约|不超过)",m.group(0))
                    or re.search(r"^\s*(?:[-~～至到—–./]|多|余|左右|以上|以下|\+|%)",after)
                    or re.search(r"(?:[-~～至到—–])\s*$",before)):
                continue
            found.append((n,m.group(0)))
    nums={n for n,_ in found}
    unlimited=UNLIMITED.search(source)
    if len(nums)==1 and not unlimited and not bounds:
        n=next(iter(nums));return {"quota":n,"quota_min":None,"quota_max":None,"quota_unlimited":False,"quota_evidence":next(e for i,e in found if i==n)}
    if unlimited and not nums and not bounds:
        return {"quota":None,"quota_min":None,"quota_max":None,"quota_unlimited":True,"quota_evidence":unlimited.group(0)}
    if not nums and not unlimited and bounds and len({(lo,hi) for lo,hi,_ in bounds})==1:
        lo,hi,evidence=bounds[0]
        return {"quota":None,"quota_min":lo,"quota_max":hi,"quota_unlimited":False,"quota_evidence":evidence}
    return {"quota":None,"quota_min":None,"quota_max":None,"quota_unlimited":False,"quota_evidence":""}


def opportunity(source, quota):
    """Ordinal public-conditions assessment; not a probability or eligibility check."""
    restrictive=RESTRICTIVE.search(source)
    work=WORK.search(source)
    lottery=LOTTERY.search(source)
    approval=APPROVAL.search(source)
    easy=EASY.search(source)
    count=quota["quota"]
    if (count is not None and count<5) or (quota.get("quota_max") is not None and quota["quota_max"]<5):
        return "较低","公布名额较少，实际竞争人数未知",quota["quota_evidence"]
    if restrictive:
        return "较低","存在明确资格限制，须核对是否满足",restrictive.group(0)
    if work and (approval or lottery):
        return "较低","存在竞争筛选且需完成额外任务",work.group(0)
    if lottery:
        return "一般","抽奖或随机分配，报名人数和实际中奖率未知",lottery.group(0)
    if approval:
        return "一般","需审核或择优，评审标准及申请人数未知",approval.group(0)
    if work:
        return "一般","需要额外任务或成果，需评估投入",work.group(0)
    if easy:
        if quota["quota_unlimited"] or (count is not None and count>=5) or (quota.get("quota_min") or 0)>=5:
            return "较高","公开条件较宽松且名额达到筛选参考值",easy.group(0)
        return "一般","公开条件较宽松，但名额未明确",easy.group(0)
    return "待评估","缺少明确申请条件或分配方式，无法判断",""


def audit(source):
    day,evidence=cutoff(source)
    quota=quota_info(source)
    level,reason,condition_evidence=opportunity(source,quota)
    return {"review_version":REVIEW_VERSION,"deadline":day,"deadline_evidence":evidence,
            "closed_evidence":closed_evidence(source),**quota,"opportunity":level,
            "opportunity_reason":reason,"opportunity_evidence":condition_evidence[:220]}


def is_expired(fields,today):
    return bool(fields.get("closed_evidence") or fields.get("deadline") and fields["deadline"]<today)


def audit_record(record,today):
    """Upgrade/prune legacy cached rows using retained verbatim evidence."""
    if record.get("review_version")==REVIEW_VERSION:
        return None if is_expired(record,today) else record
    source="。".join(str(record.get(k) or "") for k in ("title","evidence","deadline_evidence"))
    fields=audit(source)
    # Legacy explicit verified deadline remains valid; never invent a year.
    if record.get("deadline") and record["deadline"]>fields["deadline"]:
        fields["deadline"]=record["deadline"]
        fields["deadline_evidence"]=record.get("deadline_evidence","")
    if is_expired(fields,today):
        return None
    # Keep version absent on old rows so a new search will re-review full text.
    fields.pop("review_version")
    return record | fields


def passes_quota(record,policy):
    if record.get("quota_unlimited") is True:
        return True
    count=record.get("quota")
    if type(count) is int:
        return count>=policy["min_quota"]
    if type(record.get("quota_max")) is int and record["quota_max"]<policy["min_quota"]:
        return False
    if type(record.get("quota_min")) is int and record["quota_min"]>=policy["min_quota"]:
        return True
    return policy["include_unknown_quota"]


def reviewed_items(records,today,policy=None,filtered=False):
    rows=[r for record in records if (r:=audit_record(record,today)) is not None]
    return [r for r in rows if passes_quota(r,policy or DEFAULT_REVIEW)] if filtered else rows


def quota_label(record):
    if record.get("quota_unlimited"):
        return "不限"
    if type(record.get("quota")) is int:
        return str(record["quota"])+" 个"
    if type(record.get("quota_max")) is int:
        return (str(record["quota_min"])+"–" if type(record.get("quota_min")) is int else "最多 ")+str(record["quota_max"])+" 个"
    return "未公布/未确认"
