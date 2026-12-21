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
  const rows = records.filter(r => (!q || [r.title,r.hardware,r.source,r.conditions,...(r.tags||[])].join(" ").toLowerCase().includes(q))
    && (!status || r.status === status) && (!priority || r.priority === priority) && (!kind || r.kind === kind));
  byId("resultCount").textContent = "显示 " + rows.length + " 条活动";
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
    box.append(badges,el("h2",r.title),el("div",r.source+" · "+r.task,"meta"),
      el("p","申请截止："+(r.deadline||"待核实")+(r.hardware?" · "+r.hardware:"")),
      el("p",r.conditions),el("blockquote",r.evidence||"摘要证据暂缺"),
      el("div","发现："+r.first_seen+" · 最近检索："+r.last_seen+" · "+r.analysis,"meta"));
    if (r.deadline_evidence) box.append(el("div","截止证据："+r.deadline_evidence,"meta"));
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

for (const id of ["query","status","priority","kind"]) byId(id).addEventListener("input",render);
fetch("catalog.json",{cache:"no-store"}).then(res=>{
  if (!res.ok) throw new Error("catalog");
  return res.json();
}).then(data=>{
  const today = cnDate();
  records=(data.items||[]).filter(r=>!r.deadline||r.deadline>=today);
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
