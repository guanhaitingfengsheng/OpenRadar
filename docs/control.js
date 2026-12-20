"use strict";
const id = s => document.getElementById(s);
let token = "", loaded = false, editing = false;
const text = (key, value) => { id(key).textContent = value; };
const displayTime = t => t ? t.replace("T"," ") : "尚未更新";
async function api(path, data) {
  const opts = data === undefined ? {} : {method:"POST", headers:{"Content-Type":"application/json","X-OpenRadar-Token":token},body:JSON.stringify(data)};
  const response = await fetch(path, {...opts,cache:"no-store"});
  const value = await response.json();
  if(!response.ok)throw new Error(value.error||"请求失败");
  return value;
}
function update(s){
  token = s.token;loaded=true;
  text("localStatus",s.running?"正在运行":"本地服务在线");
  text("activityCount",s.activity_count);text("priceCountLocal",s.price_count);
  text("activityTime","最近更新："+displayTime(s.activity_updated));
  text("priceTime","最近更新："+displayTime(s.prices_updated));
  text("searchConfigured",s.local_search_configured?"已配置":"未配置");text("aiConfigured",s.local_ai_configured?"已配置":"未配置");
  text("taskMessage",s.message);id("taskMessage").classList.remove("error");
  text("configPath","配置目录："+s.config_directory);
  id("dataMode").value=s.mode;
  for(const name of ["syncBtn","scanBtn","dataMode","saveConfig"])id(name).disabled=s.running;
}
async function refreshStatus(){
  try { const s=await api("/api/status");update(s); }
  catch { text("localStatus","本地服务未连接");text("taskMessage","请通过 start-windows.cmd 或 python -m radar.local_ui 启动本地服务。");id("taskMessage").classList.add("error"); }
}
async function action(name){
  if(!loaded)return;
  try{update(await api("/api/action",{action:name}));}
  catch(e){text("taskMessage",e.message);id("taskMessage").classList.add("error");}
}
async function loadConfig(){
  try { id("priceConfig").value=JSON.stringify(await api("/api/config"),null,2);editing=false;text("configMessage","本地配置已载入。");}
  catch(e){text("configMessage",e.message);}
}
id("syncBtn").addEventListener("click",()=>action("sync"));
id("scanBtn").addEventListener("click",()=>action("scan"));
id("dataMode").addEventListener("change",async()=>{try{update(await api("/api/view",{mode:id("dataMode").value}));}catch(e){text("taskMessage",e.message);}});
id("priceConfig").addEventListener("input",()=>{editing=true;text("configMessage","有未保存的更改。");});
id("loadConfig").addEventListener("click",()=>{if(!editing||window.confirm("放弃未保存的本地配置？"))loadConfig();});
id("saveConfig").addEventListener("click",async()=>{
  try { const value=JSON.parse(id("priceConfig").value);update(await api("/api/config",value));editing=false;text("configMessage","已保存本地配置，可以立即采集价格。"); }
  catch(e){text("configMessage","保存失败："+e.message);}
});
for(const name of ["syncBtn","scanBtn","dataMode","saveConfig"])id(name).disabled=true;
refreshStatus().then(()=>{if(loaded)loadConfig();});
setInterval(refreshStatus,2500);
