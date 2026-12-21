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
 text("githubAccount",s.github_account?"已登录："+s.github_account:s.github_component?"未验证登录":"缺少登录组件");
 id("github_login").textContent=s.github_account?"检查账号":"登录";
 text("cloudState",s.cloud_enabled===true?"本机记录：自动监控已启用":s.cloud_enabled===false?"本机记录：已暂停":"云端尚未同步");
 text("activityCount",s.activity_count);text("priceCountLocal",s.price_count);
 text("activityTime","最近更新："+(s.activity_updated||"尚未更新").replace("T"," "));
 text("priceTime","最近更新："+(s.prices_updated||"尚未更新").replace("T"," "));
 const providers={deepseek:"DeepSeek",tavily:"Tavily",openrouter:"OpenRouter",off:"关闭"};
 text("searchConfigured",(providers[s.search_provider]||"搜索")+" · "+(s.local_search_configured?"密钥已保存":"待配置"));
 text("aiConfigured",s.ai_provider==="off"?"已关闭":(providers[s.ai_provider]||"AI")+" · "+(s.local_ai_configured?"密钥已保存":"未配置（规则筛选）"));
 text("activityOpen",s.activity_open_count);text("priceAlerts",s.price_alert_count);
 text("queryCount",s.configured_queries);text("configuredProducts",s.configured_products+" 个商品已启用");
 const u=s.usage||{},has=Object.keys(u).length>0;
 text("usageProvider",has?(providers[u.search_provider]||u.search_provider):"暂无");
 text("usageSearch",has?u.search_requests:"—");text("usageFetch",has?u.fetch_requests:"—");text("usageAI",has?u.ai_requests:"—");
 text("usageTokens",has?(u.ai_provider==="deepseek"?"DeepSeek Token：输入 "+u.prompt_tokens+" · 输出 "+u.completion_tokens+" · 缓存命中 "+u.prompt_cache_hit_tokens:"DeepSeek Token：不适用"):"完成新版搜索后显示。");
 for(const scope of ["cloud","local"]){
  const b=(s.budgets||{})[scope]||{};
  text(scope+"Budget",b.error?b.error:(scope==="cloud"&&!b.known?"未同步 / ¥"+Number(b.limit||0).toFixed(2):"¥"+Number(b.spent||0).toFixed(4)+" / ¥"+Number(b.limit||0).toFixed(2))+(b.reserved?"（预留）":b.blocked?"（已限额）":""));
  id(scope+"Progress").value=b.error?0:Math.min(1,Number(b.spent||0)/Math.max(.0001,Number(b.limit||0)));
 }
 const failed=s.activity_attempt?.status==="failed";
 id("searchDiagnostic").hidden=!failed;
 text("searchDiagnostic",failed?(s.mode==="cloud"?"云端":"本机")+"最近搜索（"+s.activity_attempt.at.replace("T"," ")+"）失败："+s.activity_attempt.message:"");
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
