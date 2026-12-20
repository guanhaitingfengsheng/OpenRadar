"use strict";
const id = name => document.getElementById(name);
const element = (tag,text,cls) => {
  const n=document.createElement(tag);
  if (text!==undefined) n.textContent=text;
  if (cls) n.className=cls;
  return n;
};
const COLORS=["#146a49","#337db5","#c58325","#956ac3","#ac5360","#579b95","#6f7b37","#875d36","#516eae","#b4488c","#428673","#bd6d2d"];
let items=[], ready=false, error=false, observer;
const number=(v)=>v===null||v===undefined||!Number.isFinite(Number(v))?null:Number(v);
const fmt=(v,c)=>number(v)===null?"—":new Intl.NumberFormat("zh-CN",{style:"currency",currency:c,maximumFractionDigits:2}).format(number(v));
const cnDay=()=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
function dateOffset(days) {
  const d=new Date(cnDay()+"T00:00:00Z");d.setUTCDate(d.getUTCDate()-days);return d.toISOString().slice(0,10);
}
function metric(label,value,cls="") {
  const box=element("div");box.append(element("span",label),element("strong",value,cls));return box;
}
function link(url,label) {
  try { const u=new URL(url); if(u.protocol!=="https:") return element("span",label); const a=element("a",label);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";return a; }
  catch {return element("span",label);}
}
function table(headers,rows) {
  const wrap=element("div",undefined,"table-wrap"); const t=element("table",undefined,"offer-table");const head=element("thead"), tr=element("tr");
  for(const h of headers) tr.append(element("th",h));
  head.append(tr);t.append(head);
  const tbody=element("tbody");
  for(const row of rows){const r=element("tr");for(const cell of row){const td=element("td");if(cell instanceof Node)td.append(cell);else td.textContent=cell;r.append(td);}tbody.append(r);}
  t.append(tbody);wrap.append(t);return wrap;
}
function draw(canvas, product, days, sources) {
  const ctx=canvas.getContext("2d");if(!ctx)return;
  const device=window.devicePixelRatio||1;
  const {width,height}=canvas.getBoundingClientRect();
  if(width===0||height===0)return;
  canvas.width=width*device;canvas.height=height*device;ctx.scale(device,device);
  const start=dateOffset(days-1), end=cnDay();
  const data=(product.history||[]).filter(r=>r.date>=start&&r.date<=end).sort((a,b)=>a.date.localeCompare(b.date));
  const anchor=number(product.anchor_price);
  const vals=data.flatMap(d=>d.offers.filter(s=>s.status==="ok"&&number(s.price)!==null).map(s=>Number(s.price)));
  if(anchor!==null)vals.push(anchor);
  ctx.fillStyle="#526a60";ctx.font="12px system-ui";
  if(!vals.length){ctx.textAlign="center";ctx.fillText("等待有效报价",width/2,height/2);return;}
  let lo=Math.min(...vals),hi=Math.max(...vals);
  const pad=Math.max((hi-lo)*.15,hi*.015,.01);
  lo=Math.max(0,lo-pad);hi+=pad;
  const L=width<450?58:74,R=12,T=22,B=34, W=width-L-R,H=height-T-B;
  const x=date=>L+(Date.parse(date)-Date.parse(start))/Math.max(Date.parse(end)-Date.parse(start),1)*W;
  const y=v=>T+(hi-v)/(hi-lo)*H;
  ctx.lineWidth=1;ctx.textAlign="right";ctx.textBaseline="middle";
  for(let i=0;i<=4;i++){const v=lo+(hi-lo)*i/4, py=y(v);ctx.strokeStyle="#d6e2db";ctx.beginPath();ctx.moveTo(L,py);ctx.lineTo(width-R,py);ctx.stroke();ctx.fillStyle="#526a60";ctx.fillText(v.toLocaleString("zh-CN",{maximumFractionDigits:1}),L-7,py);}
  ctx.textAlign="center";ctx.textBaseline="top";
  const steps=width<500?3:5;
  for(let i=0;i<=steps;i++){const d=new Date(Date.parse(start)+(Date.parse(end)-Date.parse(start))*i/steps);const ds=d.toISOString().slice(0,10);ctx.fillText(ds.slice(5),L+W*i/steps,height-B+10);}
  if(anchor!==null){ctx.strokeStyle="#7b8b7f";ctx.setLineDash([6,4]);ctx.beginPath();ctx.moveTo(L,y(anchor));ctx.lineTo(width-R,y(anchor));ctx.stroke();ctx.setLineDash([]);}
  sources.forEach((src,i)=>{
    ctx.strokeStyle=COLORS[i%COLORS.length];ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=2;
    let last=null;
    for(const observation of data){
      const offer=observation.offers.find(o=>o.id===src.id&&o.status==="ok");
      const v=offer?number(offer.price):null;
      if(v===null){last=null;continue;}
      const pt=[x(observation.date),y(v)];
      if(last && Date.parse(observation.date)-Date.parse(last.date)<=86400000*1.5){ctx.beginPath();ctx.moveTo(last.pt[0],last.pt[1]);ctx.lineTo(pt[0],pt[1]);ctx.stroke();}
      ctx.beginPath();ctx.arc(pt[0],pt[1],3.7,0,Math.PI*2);ctx.fill();last={date:observation.date,pt};
    }
  });
  if(!data.some(d=>d.offers.some(s=>s.status==="ok"))){ctx.textAlign="center";ctx.fillStyle="#526a60";ctx.fillText("当前时间段暂无有效报价",L+W/2,T+H/2);}
}
function card(p,days) {
  const root=element("article",undefined,"price-card"), head=element("div",undefined,"price-head");
  const title=element("div"),bs=element("div",undefined,"badges");
  bs.append(element("span",p.alert_met?"达到降幅阈值":p.current_price===null?"本次无有效报价":"有有效报价","badge"+(p.current_price===null?" review":"")));
  bs.append(element("span",p.anchor_mode==="manual"?"手动锚点":"首次报价锚点","badge"));
  title.append(bs,element("h2",p.name),element("div","币种 "+p.currency+" · 锚点锁定："+(p.anchor_locked_at||"待首次有效报价"),"meta"));
  head.append(title);root.append(head);
  const metrics=element("div",undefined,"price-metrics");
  let diff=number(p.change_percent);
  metrics.append(metric("锁定锚点",fmt(p.anchor_price,p.currency)),
                 metric("本次最低有效报价",fmt(p.current_price,p.currency)),
                 metric("相对锚点涨跌",diff===null?"—":(diff>0?"+":"")+diff.toFixed(2)+"%",diff===null?"":diff<=0?"down":"up"),
                 metric("保存期历史低价",fmt(p.period_low,p.currency)));
  root.append(metrics);
  root.append(element("p","降价提醒阈值："+p.alert_drop_percent+"% · 观测时间："+(p.latest?.observed_at||"暂无")+" · "+(p.current_source?"最低来源："+p.current_source:"无法获取有效报价"),"meta"));
  const sources=p.latest?.offers||[], chart=element("div",undefined,"chart-panel");
  const legend=element("div",undefined,"legend");
  for(const [i,s] of sources.entries()){const l=element("span"),dot=element("i");dot.style.background=COLORS[i%COLORS.length];l.append(dot,document.createTextNode(s.name));legend.append(l);}
  const anchorL=element("span"),dot=element("i");dot.style.background="#7b8b7f";anchorL.append(dot,document.createTextNode("价格锚点（虚线）"));legend.append(anchorL);
  const canvas=element("canvas");canvas.setAttribute("aria-label",p.name+" 历史报价曲线；完整数值见下方历史表");canvas.setAttribute("role","img");
  chart.append(legend,canvas);root.append(chart);
  if(sources.length){
    root.append(table(["商家","本次报价","状态","来源"],sources.map(s=>[s.name,fmt(s.price,p.currency),
      s.status==="ok"?"有效":s.reason||"不可用",link(s.url,"商品原文 ↗")])));
  }
  const detail=element("details",undefined,"access-history");
  detail.append(element("summary","展开历史数据"));
  const history=(p.history||[]).filter(h=>h.date>=dateOffset(days-1)).slice().reverse();
  detail.append(table(["日期",...sources.map(s=>s.name),"当日最低"],history.map(h=>[h.date,...sources.map(s=>fmt(h.offers.find(o=>o.id===s.id)?.price,p.currency)),fmt(h.best_price,p.currency)])));
  root.append(detail);
  // Rendering after insertion, and whenever the screen is resized.
  requestAnimationFrame(()=>draw(canvas,p,days,sources));
  observer.observe(canvas);
  canvas._draw=()=>draw(canvas,p,days,sources);
  return root;
}
function render(){
  const container=id("priceResults");container.replaceChildren();observer?.disconnect();
  if(!ready){const e=element("div",undefined,"empty");e.append(element("h2",error?"无法读取价格目录":"正在读取价格目录"),element("p",error?"请刷新页面，或返回概览同步云端结果。":"请稍候。"));container.append(e);return;}
  observer=new ResizeObserver(entries=>entries.forEach(e=>e.target._draw?.()));
  const q=id("productQuery").value.trim().toLowerCase(),days=Number(id("range").value),filter=id("priceFilter").value;
  const rows=items.filter(p=>(!q||p.name.toLowerCase().includes(q))&&(!filter||(filter==="alert"?p.alert_met:p.current_price===null)));
  id("productCount").textContent="显示 "+rows.length+" 个商品";
  if(!rows.length){const e=element("div",undefined,"empty");e.append(element("h2",items.length?"没有符合条件的商品":"尚无价格追踪记录"),element("p",items.length?"请修改筛选条件。":"先在本地添加商品和商家链接，再同步并运行监控。"));
    if(!items.length){const a=element("a","配置追踪商品 →","button-link");a.href="monitor.html?tab=prices";e.append(a);}container.append(e);return;}
  for(const p of rows)container.append(card(p,days));
}
for(const name of ["productQuery","range","priceFilter"])id(name).addEventListener("input",render);
fetch("prices.json",{cache:"no-store"}).then(r=>{if(!r.ok)throw new Error();return r.json();}).then(d=>{
  items=(d.items||[]).filter(p=>p.enabled);ready=true;
  id("priceUpdated").textContent=d.updated_at?"最近采集："+d.updated_at.replace("T"," "):"尚未采集价格";
  id("trackedCount").textContent=items.length;id("pricedCount").textContent=items.filter(p=>p.current_price!==null).length;id("alertCount").textContent=items.filter(p=>p.alert_met).length;render();
}).catch(()=>{error=true;render();});
render();
