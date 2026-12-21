"use strict";
const byId = id => document.getElementById(id);
const el = (name, text, cls) => {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
let records = [];
let loaded = false;
let loadError = false;
let initialized = false;
let attempt = null;
const ranks={"较高":0,"一般":1,"待评估":2,"较低":3};
function quotaLabel(r){
  if(r.quota_unlimited)return "不限";
  if(Number.isInteger(r.quota))return r.quota+" 个";
  if(Number.isInteger(r.quota_max))return (Number.isInteger(r.quota_min)?r.quota_min+"–":"最多 ")+r.quota_max+" 个";
  return "未公布 / 未确认";
}
function quotaPass(r){
  const min=Math.max(1,Number(byId("quotaFilter").value)||1);
  if(r.quota_unlimited)return true;
  if(Number.isInteger(r.quota))return r.quota>=min;
  if(Number.isInteger(r.quota_max)&&r.quota_max<min)return false;
  if(Number.isInteger(r.quota_min)&&r.quota_min>=min)return true;
  return byId("unknownQuota").checked;
}
const cnDate = () => new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Shanghai", year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());

function empty(title, body) {
  const box = el("div", undefined, "empty");
  box.append(el("h2", title), el("p", body));
  return box;
}
function render() {
  const target = byId("results");
  target.replaceChildren();
  if (!loaded) {
    target.append(empty(loadError ? "暂时无法读取活动目录" : "正在读取活动目录", loadError ? "请刷新页面，或返回概览同步云端结果。" : "请稍候。"));
    return;
  }
  const q = byId("query").value.trim().toLowerCase();
  const status = byId("status").value;
  const priority = byId("priority").value;
  const kind = byId("kind").value;
  const opportunity=byId("opportunityFilter").value;
  const eligible=records.filter(quotaPass);
  const rows = eligible.filter(r => (!opportunity || (r.opportunity||"待评估")===opportunity) && (!q || [r.title,r.hardware,r.source,r.conditions,...(r.tags||[])].join(" ").toLowerCase().includes(q))
    && (!status || r.status === status) && (!priority || r.priority === priority) && (!kind || r.kind === kind)).sort((a,b)=>((ranks[a.opportunity]??2)-(ranks[b.opportunity]??2)));
  byId("resultCount").textContent = "显示 " + rows.length + " 条活动"+(records.length!==eligible.length?" · 名额筛选隐藏 "+(records.length-eligible.length)+" 条":"");
  byId("openCount").textContent=eligible.filter(r=>r.status==="可能开放").length;
  byId("reviewCount").textContent=eligible.filter(r=>r.status==="待核实").length;
  if (!rows.length) {
    target.append(empty(!initialized && attempt?.status==="failed" ? "搜索未成功" : initialized ? "没有符合筛选条件的活动" : "等待首次搜索",
      !initialized && attempt?.status==="failed" ? "请根据上方错误修正配置。失败不等于没有活动。" : initialized ? "尝试修改筛选条件；没有结果不代表所有平台都没有活动。" : "前往概览，选择本机采集，或运行云端任务后刷新云端结果。"));
    return;
  }
  for (const r of rows) {
    const box = el("article",undefined,"card");
    const badges = el("div",undefined,"badges");
    badges.append(el("span",r.status,"badge"+(r.status==="待核实"?" review":"")),
      el("span",r.kind,"badge"));
    if (r.priority==="高") badges.append(el("span","重点关注","badge"));
    badges.append(el("span","机会 · "+(r.opportunity||"待评估"),"badge opportunity-"+(ranks[r.opportunity]??2)));
    box.append(badges,el("h2",r.title),el("div",r.source+" · "+r.task,"meta"),
      el("p","申请截止："+(r.deadline||"待核实")+(r.hardware?" · "+r.hardware:"")),
      el("p","申领名额："+quotaLabel(r)),
      el("p",r.conditions),el("p",r.opportunity_reason||"缺少明确条件，暂无法评估","meta"),el("blockquote",r.evidence||"摘要证据暂缺"),
      el("div","发现："+r.first_seen+" · 最近检索："+r.last_seen+" · "+r.analysis,"meta"));
    if (r.deadline_evidence) box.append(el("div","截止证据："+r.deadline_evidence,"meta"));
    if (r.quota_evidence) box.append(el("div","名额证据："+r.quota_evidence,"meta"));
    if (r.opportunity_evidence) box.append(el("div","机会评估依据："+r.opportunity_evidence,"meta"));
    try {
      const url = new URL(r.url);
      if (["http:","https:"].includes(url.protocol)) {
        const a = el("a","查看活动原文 ↗");
        a.href=url.href;a.target="_blank";a.rel="noopener noreferrer";box.append(a);
      }
    } catch {}
    target.append(box);
  }
}

for (const id of ["query","status","priority","kind","quotaFilter","unknownQuota","opportunityFilter"]) byId(id).addEventListener("input",render);
fetch("catalog.json",{cache:"no-store"}).then(res=>{
  if (!res.ok) throw new Error("catalog");
  return res.json();
}).then(data=>{
  const today = cnDate();
  records=(data.items||[]).filter(r=>!r.closed_evidence&&(!r.deadline||r.deadline>=today));
  byId("quotaFilter").value=data.review?.min_quota??5;byId("unknownQuota").checked=data.review?.include_unknown_quota??true;
  initialized=Boolean(data.updated_at);loaded=true;attempt=data.last_attempt;
  if(attempt?.status==="failed"){
    byId("activityDiagnostic").hidden=false;
    byId("activityDiagnostic").textContent="最近一次搜索失败："+attempt.message+(initialized?" 当前保留的是之前的结果。":" 尚无成功结果。");
  }
  byId("updated").textContent=initialized ? "最近搜索："+data.updated_at.replace("T"," ").replace("+08:00"," (UTC+8)") : "尚未完成搜索";
  byId("openCount").textContent=records.filter(r=>r.status==="可能开放").length;
  byId("reviewCount").textContent=records.filter(r=>r.status==="待核实").length;
  byId("newCount").textContent=data.run?.new_open??"—";
  for(const kind of [...new Set(records.map(r=>r.kind))].sort()) byId("kind").append(el("option",kind));
  if(data.run && data.run.successful_queries < data.run.queries) byId("updated").textContent+=" · 部分搜索失败";
  render();
}).catch(()=>{ loadError=true;render(); });
render();
