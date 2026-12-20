"use strict";
const id = name => document.getElementById(name);
const msg = (value, error=false) => { id("settingsMessage").textContent=value;id("settingsMessage").classList.toggle("error",error); };
const SEARCH = ["TAVILY_API_KEY","OPENROUTER_API_KEY","OPENROUTER_MODEL"];
const MAIL = ["SMTP_HOST","SMTP_USERNAME","SMTP_PASSWORD","SMTP_TO","SMTP_FROM","SMTP_SECURITY","SMTP_PORT","ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"];
const MASKED = new Set(["TAVILY_API_KEY","OPENROUTER_API_KEY","SMTP_PASSWORD"]);
const FLAGS = new Set(["ENABLE_EMAIL","EMAIL_INCLUDE_UNVERIFIED"]);
const CONTROL = [...SEARCH,...MAIL,...[...MASKED].map(k=>k+"_clear"),"saveSearch","saveMail","syncSearch","syncMail","testMail"];
let token = "", ready=false, busy=false, lastAction=null;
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
  id("searchBadge").textContent=s.present.TAVILY_API_KEY?"已配置":"待配置";
  id("searchBadge").classList.toggle("review",!s.present.TAVILY_API_KEY);
  const mailReady=Boolean(s.values.SMTP_HOST&&s.values.SMTP_USERNAME&&s.values.SMTP_TO&&s.present.SMTP_PASSWORD);
  id("mailBadge").textContent=mailReady?"参数已填写":"待配置";
  id("mailBadge").classList.toggle("review",!mailReady);
  id("storageStatus").textContent="本地存储："+s.storage;
  id("legacyWarning").hidden=!s.legacy_file;
  id("cliBadge").textContent=s.gh_installed?"GitHub CLI 已安装":"未安装 GitHub CLI";
  id("cliBadge").classList.toggle("review",!s.gh_installed);
  id("syncRepo").textContent=s.repository;
}
async function load(){
  if(location.hostname!=="127.0.0.1"){msg("仅可通过本地 OpenRadar 服务修改参数，请双击 start-windows.cmd。",true);return;}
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
    const question=action==="test_mail"
      ?"确认向 "+recipient+" 发送一封测试邮件？这封邮件不代表活动或降价。"
      :action==="sync_mail_settings"
      ?"确认将本机邮件配置同步至 GitHub 仓库 "+id("syncRepo").textContent+"？同步将暂时关闭云端邮件，成功后按本机开关设置恢复。"
      :"确认将本机搜索密钥和免费模型设置同步到 GitHub 仓库 "+id("syncRepo").textContent+"？空白密钥不删除云端已有值。";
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
id("syncSearch").addEventListener("click",()=>runAction("search","sync_search_settings"));
id("syncMail").addEventListener("click",()=>runAction("mail","sync_mail_settings"));
id("testMail").addEventListener("click",()=>runAction("mail","test_mail"));
disable(true);load();setInterval(poll,2000);
