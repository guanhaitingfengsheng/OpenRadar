"use strict";
const id = name => document.getElementById(name);
const msg = (value, error=false) => { id("settingsMessage").textContent=value;id("settingsMessage").classList.toggle("error",error); };
const SEARCH = ["SEARCH_PROVIDER","AI_PROVIDER","DEEPSEEK_API_KEY","DEEPSEEK_MODEL","DEEPSEEK_FETCH_LIMIT","TAVILY_API_KEY","OPENROUTER_API_KEY","OPENROUTER_MODEL"];
const MAIL = ["SMTP_HOST","SMTP_USERNAME","SMTP_PASSWORD","SMTP_TO","SMTP_FROM","SMTP_SECURITY","SMTP_PORT","ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"];
const MASKED = new Set(["TAVILY_API_KEY","OPENROUTER_API_KEY","DEEPSEEK_API_KEY","SMTP_PASSWORD"]);
const FLAGS = new Set(["ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"]);
const CONTROL = [...SEARCH,...MAIL,...[...MASKED].map(k=>k+"_clear"),"saveSearch","saveMail","testMail","presetDeepSeek","presetMixed"];
let token = "", ready=false, busy=false, lastAction=null;
function providerRows(){
 const search=id("SEARCH_PROVIDER").value,ai=id("AI_PROVIDER").value,ds=search==="deepseek"||ai==="deepseek";
 for(const [name,show] of Object.entries({deepseekKeyRow:ds,deepseekCost:ds,tavilyKeyRow:search==="tavily",openrouterKeyRow:ai==="openrouter",deepseekModelRow:ai==="deepseek",fetchRow:ds,openrouterModelRow:ai==="openrouter",advancedProvider:ds||ai==="openrouter"}))id(name).hidden=!show;
 id("presetDeepSeek").classList.toggle("selected",search==="deepseek"&&ai==="deepseek");id("presetMixed").classList.toggle("selected",search==="tavily"&&ai==="openrouter");
}
function disable(value){for(const k of CONTROL)id(k).disabled=value;}
async function request(path,data){
  const opts={cache:"no-store",headers:{"X-OpenRadar-Token":token}};
  if(data!==undefined){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(data);}
  const r=await fetch(path,opts);const v=await r.json();
  if(!r.ok)throw Error(v.error||"本地请求失败");return v;
}
function show(s,section){
  const keys=section==="search"?SEARCH:section==="mail"?MAIL:[...SEARCH,...MAIL];
  for(const k of keys){
    if(MASKED.has(k)){
      id(k).value="";id(k+"_clear").checked=false;
      id(k+"_status").textContent=s.present[k]?"已配置 · 留空不变":"未配置";
    }else if(FLAGS.has(k)){id(k).checked=s.values[k]==="true";}
    else{id(k).value=s.values[k]||"";}
  }
  const searchReady=s.present[s.values.SEARCH_PROVIDER==="deepseek"?"DEEPSEEK_API_KEY":"TAVILY_API_KEY"];
  id("searchBadge").textContent=searchReady?"已配置":"待配置";
  id("searchBadge").classList.toggle("review",!searchReady);
  providerRows();if(s.values.ENABLE_EMAIL==="true")id("mailDetails").open=true;
  const mailReady=Boolean(s.values.SMTP_HOST&&s.values.SMTP_USERNAME&&s.values.SMTP_TO&&s.present.SMTP_PASSWORD);
  id("mailBadge").textContent=mailReady?"参数已填写":"待配置";
  id("mailBadge").classList.toggle("review",!mailReady);
  id("storageStatus").textContent="本地存储："+s.storage;
  id("legacyWarning").hidden=!s.legacy_file;
  id("cliBadge").textContent=s.gh_installed?"GitHub 登录组件就绪":"缺少 GitHub 登录组件";
  id("cliBadge").classList.toggle("review",!s.gh_installed);
  id("syncRepo").textContent=s.repository;
}
async function load(){
  if(location.hostname!=="127.0.0.1"){msg("仅可通过本地 OpenRadar 服务修改参数，请启动 OpenRadar.exe。",true);return;}
  try{
    const status=await request("/api/status");token=status.token;
    show(await request("/api/settings"));ready=true;busy=status.running;
    id("settingStatus").textContent=busy?"任务执行中":"本地服务在线";disable(busy);
    msg("配置已载入。保存本机不会自动修改 GitHub。");
  }catch(e){msg("无法读取本地配置："+e.message,true);}
}
async function save(section){
  if(!ready||busy)throw Error("本地服务未就绪");
  const keys=section==="search"?SEARCH:MAIL, changes={}, clear=[];
  for(const k of keys){
    if(FLAGS.has(k))changes[k]=id(k).checked?"true":"false";
    else changes[k]=id(k).value;
    if(MASKED.has(k)&&id(k+"_clear").checked)clear.push(k);
  }
  const result=await request("/api/settings",{section,changes,clear});
  show(result,section);msg("已保存本机参数。尚未同步云端。");
  return result;
}
async function runAction(section,action){
  try{
    await save(section);
    const recipient=id("SMTP_TO").value;
    const question="确认向 "+recipient+" 发送一封测试邮件？这封邮件不代表活动或降价。";
    if(!window.confirm(question))return;
    const s=await request("/api/action",{action});lastAction=action;busy=s.running;disable(true);msg(s.message);
  }catch(e){msg(e.message,true);}
}
async function poll(){
  if(!ready)return;
  try{
    const s=await request("/api/status");
    id("settingStatus").textContent=s.running?"任务执行中":"本地服务在线";
    busy=s.running;disable(busy);
    if(lastAction&&s.action===lastAction){
      msg(s.message);if(!busy)lastAction=null;
    }
  }catch(e){disable(true);msg("本地服务连接中断。",true);}
}
id("SMTP_SECURITY").addEventListener("change",()=>{id("SMTP_PORT").value=id("SMTP_SECURITY").value==="ssl"?"465":"587";});
id("saveSearch").addEventListener("click",()=>save("search").catch(e=>msg(e.message,true)));
id("saveMail").addEventListener("click",()=>save("mail").catch(e=>msg(e.message,true)));
id("testMail").addEventListener("click",()=>runAction("mail","test_mail"));
for(const k of ["SEARCH_PROVIDER","AI_PROVIDER"])id(k).addEventListener("change",providerRows);
id("presetDeepSeek").onclick=()=>{id("SEARCH_PROVIDER").value="deepseek";id("AI_PROVIDER").value="deepseek";providerRows();msg("已选择 DeepSeek，填写密钥后保存。");};
id("presetMixed").onclick=()=>{id("SEARCH_PROVIDER").value="tavily";id("AI_PROVIDER").value="openrouter";providerRows();msg("已选择 Tavily + OpenRouter；保存后生效。");};
disable(true);load();setInterval(poll,2000);
