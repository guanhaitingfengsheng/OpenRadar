"use strict";
const id=s=>document.getElementById(s);
let data=null,token="",dirty=false;
const msg=(s,error=false)=>{id("message").textContent=s;id("message").classList.toggle("error",error);};
function el(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;}
function uid(prefix){return prefix+"-"+crypto.getRandomValues(new Uint32Array(3)).join("-");}
function field(parent,label,value,change,type="text",opts){
 const box=el("div","field"),lab=el("label",null,label),input=el(type==="textarea"?"textarea":type==="select"?"select":"input");
 if(type==="select"){for(const [v,n] of opts){const o=el("option",null,n);o.value=v;input.append(o);}}else if(type==="textarea"){input.rows=3;}else input.type=type;
 if(type==="checkbox"){input.checked=!!value;lab.className="check";lab.prepend(input);}else{input.value=value??"";lab.append(input);}
 input.addEventListener(type==="checkbox"||type==="select"?"change":"input",()=>{change(type==="checkbox"?input.checked:input.value);dirty=true;msg("有未保存的更改。");});
 box.append(lab);parent.append(box);return input;
}
function btn(label,fn){const b=el("button",null,label);b.type="button";b.onclick=()=>{fn();dirty=true;msg("有未保存的更改。");};return b;}
function render(){
 id("tasks").replaceChildren();id("products").replaceChildren();
 data.tasks.tasks.forEach((t,i)=>{
   const card=el("article","monitor-card"),grid=el("div","setting-fields");
   field(grid,"任务名称",t.name,v=>t.name=v);field(grid,"启用任务",t.enabled!==false,v=>t.enabled=v,"checkbox");card.append(grid);
   field(card,"搜索词（每行一条）",t.queries.join("\n"),v=>t.queries=v.split("\n").map(x=>x.trim()).filter(Boolean),"textarea");
   card.append(btn("删除任务",()=>{data.tasks.tasks.splice(i,1);render();}));id("tasks").append(card);
 });
 data.prices.products.forEach((p,i)=>{
  const card=el("details","monitor-card product-editor"),grid=el("div","setting-fields");
  card.open=p.enabled||!p.name;card.append(el("summary",null,(p.name||"新商品")+" · "+(p.enabled?"启用":"停用")));
  field(grid,"商品名称",p.name,v=>p.name=v);field(grid,"启用商品",p.enabled,v=>p.enabled=v,"checkbox");
  field(grid,"币种",p.currency,v=>p.currency=v.toUpperCase(),"select",[["CNY","CNY 人民币"],["JPY","JPY 日元"],["USD","USD 美元"],["EUR","EUR 欧元"],["GBP","GBP 英镑"]]);
  field(grid,"锁定价格锚点（空为首次报价）",p.anchor_price,v=>p.anchor_price=v.trim()||null);
  field(grid,"提醒降幅百分比",p.alert_drop_percent,v=>p.alert_drop_percent=v);field(grid,"允许降价提醒",p.alert_enabled!==false,v=>p.alert_enabled=v,"checkbox");
  card.append(grid,el("p","meta","追踪编号："+p.id));
  p.sources.forEach((s,j)=>{
   const box=el("div","monitor-source"),fields=el("div","setting-fields");
   field(fields,"商家名称",s.name,v=>s.name=v);
   field(fields,"公开商品 URL",s.url,v=>s.url=v,"url");
   field(fields,"商品精确匹配字段",s.match_field,v=>s.match_field=v,"select",["mpn","sku","gtin","gtin8","gtin12","gtin13","gtin14","name"].map(x=>[x,x]));
   field(fields,"匹配值（型号/条码/商品名）",s.match_value,v=>s.match_value=v);
   box.append(fields,btn("移除商家",()=>{p.sources.splice(j,1);render();}));card.append(box);
  });
  const row=el("div","control-actions");
  row.append(btn("＋ 添加商家",()=>{p.sources.push({id:uid("s"),name:"",url:"",match_field:"mpn",match_value:""});render();}),
    btn("开启新追踪 ID",()=>{if(confirm("新 ID 会独立记录价格历史。确认？")){p.id=uid("p");render();}}),
    btn("移除商品",()=>{data.prices.products.splice(i,1);render();}));
  card.append(row);id("products").append(card);
 });
}
async function api(path,obj){const o={cache:"no-store",headers:{"X-OpenRadar-Token":token}};if(obj!==undefined){o.method="POST";o.headers["Content-Type"]="application/json";o.body=JSON.stringify(obj);}const r=await fetch(path,o),v=await r.json();if(!r.ok)throw Error(v.error||"请求失败");return v;}
for(let h=0;h<24;h++){const o=el("option",null,String(h).padStart(2,"0")+":17");o.value=h;id("schedule_hour").append(o);}
function showSchedule(){
 if(!data)return;
 const p=data.tasks.schedule;
 id("schedulePreview").textContent=!Number.isInteger(p.interval_days)||p.interval_days<0||p.interval_days>30?"请输入 0–30 天":p.interval_days===0?"仅手动":(p.interval_days===1?"每天":"每 "+p.interval_days+" 天")+" · "+String(p.hour).padStart(2,"0")+":17";
 id("schedule_hour").disabled=p.interval_days===0;
}
for(const [field,key] of [["interval_days","interval_days"],["schedule_hour","hour"]])id(field).oninput=()=>{
 if(data){data.tasks.schedule[key]=id(field).value===""?null:Number(id(field).value);dirty=true;showSchedule();msg("有未保存的更改。");}
};
const searchFields=["max_queries","max_results","max_classifications","time_range"];
for(const k of searchFields)id(k).oninput=()=>{if(data){data.tasks.search[k]=k==="time_range"?id(k).value:Number(id(k).value);dirty=true;msg("有未保存的更改。");}};
for(const k of ["min_quota","include_unknown_quota"])id(k).oninput=()=>{if(data){data.tasks.review[k]=k==="min_quota"?Number(id(k).value):id(k).checked;dirty=true;msg("有未保存的更改。");}};
id("keywords").oninput=()=>{if(data){data.tasks.priority_keywords=id("keywords").value.split(/[,，]/).map(x=>x.trim()).filter(Boolean);dirty=true;}};
id("addTask").onclick=()=>{if(data){data.tasks.tasks.push({name:"新搜索任务",enabled:true,queries:[]});render();dirty=true;}};
id("addProduct").onclick=()=>{if(data){data.prices.products.push({id:uid("p"),name:"",enabled:false,currency:"CNY",anchor_price:null,alert_drop_percent:"10",alert_enabled:true,sources:[{id:uid("s"),name:"",url:"",match_field:"mpn",match_value:""}]});render();dirty=true;}};
id("save").disabled=true;
id("save").onclick=async()=>{try{data=await api("/api/monitor",data);dirty=false;msg("保存成功。返回监控中心同步配置后，云端才会更新。");}catch(e){msg(e.message,true);}};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
(async()=>{try{token=(await api("/api/status")).token;data=await api("/api/monitor");id("keywords").value=data.tasks.priority_keywords.join("，");for(const k of searchFields)id(k).value=data.tasks.search[k];id("interval_days").value=data.tasks.schedule.interval_days;id("schedule_hour").value=data.tasks.schedule.hour;showSchedule();id("min_quota").value=data.tasks.review?.min_quota??5;id("include_unknown_quota").checked=data.tasks.review?.include_unknown_quota??true;render();id("save").disabled=false;msg("本机配置已载入。");}catch(e){msg("无法读取本机配置。请启动 OpenRadar。",true);}})();

function tab(product){
 id("taskConfig").hidden=product;id("productConfig").hidden=!product;
 id("tabTasks").setAttribute("aria-selected",String(!product));id("tabProducts").setAttribute("aria-selected",String(product));
}
id("tabTasks").onclick=()=>tab(false);id("tabProducts").onclick=()=>tab(true);

if(new URLSearchParams(location.search).get("tab")==="prices")tab(true);
