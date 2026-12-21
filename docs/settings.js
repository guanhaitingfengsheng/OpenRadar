"use strict";
const id = name => document.getElementById(name);
const msg = (value, error=false) => { id("settingsMessage").textContent=value;id("settingsMessage").classList.toggle("error",error); };
const SEARCH = ["SEARCH_PROVIDER","AI_PROVIDER","DEEPSEEK_API_KEY","DEEPSEEK_MODEL","DEEPSEEK_FETCH_LIMIT","TAVILY_API_KEY","OPENROUTER_API_KEY","OPENROUTER_MODEL","DEEPSEEK_CLOUD_BUDGET","DEEPSEEK_LOCAL_BUDGET"];
const MAIL = ["SMTP_HOST","SMTP_USERNAME","SMTP_PASSWORD","SMTP_TO","SMTP_FROM","SMTP_SECURITY","SMTP_PORT","ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"];
const MASKED = new Set(["TAVILY_API_KEY","OPENROUTER_API_KEY","DEEPSEEK_API_KEY","SMTP_PASSWORD"]);
const FLAGS = new Set(["ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"]);
const CONTROL = [...SEARCH,...MAIL,...[...MASKED].map(k=>k+"_clear"),"saveSearch","saveMail","testMail","presetDeepSeek","presetMixed","mailQQ","mail163","mailGmail","sameEmail"];
let token = "", ready=false, busy=false, lastAction=null;
const mailMsg=(value,error=false)=>{id("mailMessage").textContent=value;id("mailMessage").classList.toggle("error",error);};
function budgetTotal(){const a=Number(id("DEEPSEEK_CLOUD_BUDGET").value),b=Number(id("DEEPSEEK_LOCAL_BUDGET").value);id("budgetTotal").textContent=Number.isFinite(a+b)?(a+b).toFixed(2)+" 元 / 月":"—";}
function showMail(s){
 const m=s.mail||{ready:false,missing:[],present:{},error:"无法读取邮件配置状态"};
 const labels={SMTP_HOST:"SMTP 服务器",SMTP_USERNAME:"发件账号",SMTP_PASSWORD:"授权码",SMTP_TO:"收件邮箱"};
 id("mailReadiness").replaceChildren();
 for(const [key,label] of Object.entries(labels)){
  const row=document.createElement("span");row.className="mail-chip"+(m.present[key]?" complete":" missing");
  row.textContent=(m.present[key]?"✓ ":"○ ")+label;id("mailReadiness").append(row);
 }
 id("mailBadge").textContent=m.ready?"已保存 · 可测试":m.missing.length?"缺 "+m.missing.length+" 项":"需核对";
 id("mailBadge").classList.toggle("review",!m.ready);
 if(!m.ready)id("mailDetails").open=true;
 mailMsg(m.ready?"邮件配置已保存。可发送测试邮件。":(m.error||"请补全邮件参数"),!m.ready);
}

function providerRows(){
 const search=id("SEARCH_PROVIDER").value,ai=id("AI_PROVIDER").value,ds=search==="deepseek"||ai==="deepseek";
 for(const [name,show] of Object.entries({deepseekKeyRow:ds,deepseekCost:ds,budgetFields:ds,tavilyKeyRow:search==="tavily",openrouterKeyRow:ai==="openrouter",deepseekModelRow:ai==="deepseek",fetchRow:ds,openrouterModelRow:ai==="openrouter",advancedProvider:ds||ai==="openrouter"}))id(name).hidden=!show;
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
  id("searchBadge").textContent=searchReady?"密钥已保存":"待配置";
  id("searchBadge").classList.toggle("review",!searchReady);
  providerRows();if(s.values.ENABLE_EMAIL==="true")id("mailDetails").open=true;
  if(section!=="search")showMail(s);
  budgetTotal();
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
  show(result,section);
  if(section==="mail"){
    const m=result.mail;
    mailMsg(m.ready?"邮件配置已保存，尚未同步云端。可点击发送测试邮件。":"已保存已填写项；"+m.error,!m.ready);
    msg(m.ready?"邮件设置已保存。":"邮件设置已部分保存，请补全下方缺失项。",!m.ready);
  }else{msg("已保存本机搜索与预算设置。尚未同步云端。");}
  return result;
}
async function runAction(section,action){
  try{
    const saved=await save(section);
    if(!saved.mail.ready)return;
    const recipient=id("SMTP_TO").value;
    const question="确认向 "+recipient+" 发送一封测试邮件？这封邮件不代表活动或降价。";
    if(!window.confirm(question))return;
    const s=await request("/api/action",{action});lastAction=action;busy=s.running;disable(true);msg(s.message);mailMsg(s.message);
  }catch(e){msg(e.message,true);mailMsg(e.message,true);}
}
async function poll(){
  if(!ready)return;
  try{
    const s=await request("/api/status");
    id("settingStatus").textContent=s.running?"任务执行中":"本地服务在线";
    busy=s.running;disable(busy);
    if(lastAction&&s.action===lastAction){
      const failed=!s.running&&!s.message.includes("已被 SMTP 接受");msg(s.message,failed);mailMsg(s.message,failed);if(!busy)lastAction=null;
    }
  }catch(e){disable(true);msg("本地服务连接中断。",true);}
}
id("SMTP_SECURITY").addEventListener("change",()=>{id("SMTP_PORT").value=id("SMTP_SECURITY").value==="ssl"?"465":"587";});
id("saveSearch").addEventListener("click",()=>save("search").catch(e=>msg(e.message,true)));
id("saveMail").addEventListener("click",()=>save("mail").catch(e=>{msg(e.message,true);mailMsg(e.message,true);}));
id("testMail").addEventListener("click",()=>runAction("mail","test_mail"));
for(const k of ["SEARCH_PROVIDER","AI_PROVIDER"])id(k).addEventListener("change",providerRows);
id("presetDeepSeek").onclick=()=>{id("SEARCH_PROVIDER").value="deepseek";id("AI_PROVIDER").value="deepseek";providerRows();msg("已选择 DeepSeek，填写密钥后保存。");};
id("presetMixed").onclick=()=>{id("SEARCH_PROVIDER").value="tavily";id("AI_PROVIDER").value="openrouter";providerRows();msg("已选择 Tavily + OpenRouter；保存后生效。");};
for(const k of ["DEEPSEEK_CLOUD_BUDGET","DEEPSEEK_LOCAL_BUDGET"])id(k).addEventListener("input",budgetTotal);
for(const [key,host] of Object.entries({mailQQ:"smtp.qq.com",mail163:"smtp.163.com",mailGmail:"smtp.gmail.com"}))id(key).onclick=()=>{
 id("SMTP_HOST").value=host;id("SMTP_SECURITY").value="ssl";id("SMTP_PORT").value="465";mailMsg("已填充邮箱服务器与端口，请核对账号、授权码、收件邮箱并保存。");
};
id("sameEmail").onclick=()=>{id("SMTP_TO").value=id("SMTP_USERNAME").value.trim();mailMsg("已将发件账号填入接收提醒邮箱，请保存。");};
disable(true);load();setInterval(poll,2000);
