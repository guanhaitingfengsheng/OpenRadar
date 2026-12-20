"use strict";
if(location.hostname==="127.0.0.1"){
  fetch("/api/status",{cache:"no-store"}).then(r=>r.ok?r.json():null).then(s=>{
    if(!s||!s.token)return;
    const nav=document.querySelector("nav");
    const a=document.createElement("a");a.href="control.html";a.textContent="监控中心";nav.prepend(a);
    const monitor=document.createElement("a");monitor.href="monitor.html";monitor.textContent="监控配置";nav.append(monitor);
    const settings=document.createElement("a");settings.href="settings.html";settings.textContent="参数设置";nav.append(settings);
    const badge=document.createElement("span");badge.className="timestamp";
    badge.textContent=s.mode==="cloud"?" · 云端副本":" · 本地目录";nav.append(badge);
  }).catch(()=>{});
}
