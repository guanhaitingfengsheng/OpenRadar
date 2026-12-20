"use strict";
if(location.hostname==="127.0.0.1"){
 fetch("/api/status",{cache:"no-store"}).then(r=>r.ok?r.json():null).then(s=>{
  if(!s||!s.token)return;
  const stamp=document.querySelector("header .timestamp");
  if(stamp){const mode=document.createElement("span");mode.className="source-label";mode.textContent=s.mode==="cloud"?"云端结果":"本机采集";stamp.before(mode);}
 }).catch(()=>{});
}
