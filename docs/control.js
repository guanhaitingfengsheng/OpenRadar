"use strict";
const id=s=>document.getElementById(s);
let token="",loaded=false,reportError="";
const text=(key,val)=>id(key).textContent=val;
const actions={syncBtn:"sync",scanBtn:"scan",github_login:"github_login",github_check:"github_check",publish:"publish",publish_run:"publish_run",pause_cloud:"pause_cloud",cloud_run:"cloud_run"};
const questions={publish:"将本机全部配置写入目标仓库的 Actions Secret，并开启每日自动监控？",publish_run:"同步全部私密配置并立即启动采集？本次可能使用搜索 API 额度，并按设置发送邮件。",pause_cloud:"将本机配置同步为暂停状态？已运行的任务不受影响。",cloud_run:"立即启动 GitHub 云端监控？可能使用 API 额度，并按设置发送邮件。",scanBtn:"立即在本机联网采集？可能消耗搜索 API 额度。"};
async function api(path,data){
 const opts={cache:"no-store",headers:{"X-OpenRadar-Token":token}};
 if(data!==undefined){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(data);}
 const r=await fetch(path,opts),v=await r.json();if(!r.ok)throw Error(v.error||"请求失败");return v;
}
function update(s){
 token=s.token;loaded=true;
 text("localStatus",s.running?"正在运行":"本地服务在线");
 text("githubAccount",s.github_account?"已登录："+s.github_account:s.github_component?"登录组件就绪 · 未验证":"缺少 GitHub 登录组件");
 text("cloudState","本机最近同步状态："+(s.cloud_enabled===true?"自动监控已启用":s.cloud_enabled===false?"已暂停":"未知／未同步"));
 text("activityCount",s.activity_count);text("priceCountLocal",s.price_count);
 text("activityTime","最近更新："+(s.activity_updated||"尚未更新").replace("T"," "));
 text("priceTime","最近更新："+(s.prices_updated||"尚未更新").replace("T"," "));
 text("searchConfigured",s.local_search_configured?"已配置":"未配置");text("aiConfigured",s.local_ai_configured?"已配置":"未配置");
 text("taskMessage",reportError||s.message);id("taskMessage").classList.toggle("error",!!reportError);
 text("configPath","配置目录："+s.config_directory);id("dataMode").value=s.mode;
 for(const name of [...Object.keys(actions),"dataMode"])id(name).disabled=s.running||(!s.github_component&&["github_login","github_check","publish","publish_run","pause_cloud","cloud_run"].includes(name));
}
async function refresh(){try{update(await api("/api/status"));}catch(e){text("localStatus","本地服务未连接");text("taskMessage","请启动 OpenRadar.exe 或本地源码服务。");for(const n of Object.keys(actions))id(n).disabled=true;}}
for(const [button,action] of Object.entries(actions)){id(button).disabled=true;id(button).onclick=async()=>{
 if(!loaded||questions[button]&&!confirm(questions[button]))return;
 reportError="";try{update(await api("/api/action",{action}));}catch(e){reportError=e.message;text("taskMessage",reportError);}
};}
id("dataMode").onchange=async()=>{try{reportError="";update(await api("/api/view",{mode:id("dataMode").value}));}catch(e){reportError=e.message;}};
refresh();setInterval(refresh,2000);
