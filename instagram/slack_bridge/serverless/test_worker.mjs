import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import worker,{ verifySlack, parseMention, sanitizeJPEG, counter } from "./worker.mjs";

const env={SLACK_APP_ID:"AEXAMPLE",SLACK_TEAM_ID:"TEXAMPLE",SLACK_CHANNEL_ID:"CEXAMPLE",SLACK_ALLOWED_USERS:"UEXAMPLE,UEDITOR",SLACK_BOT_USER_ID:"UBOT",BRIDGE_MODE:"dry_run"};
const body=(text,extra={})=>({type:"event_callback",api_app_id:"AEXAMPLE",team_id:"TEXAMPLE",event:{type:"app_mention",user:"UEXAMPLE",channel:"CEXAMPLE",ts:"1700000000.0001",text,files:[{id:"FEXAMPLE"}],...extra}});
test("authentic Slack HMAC only; replay and modified body rejected",async()=>{
  const s="example",t="1700000000",raw='{"hello":1}',sig="v0="+createHmac("sha256",s).update(`v0:${t}:${raw}`).digest("hex");
  assert.equal(await verifySlack(s,t,sig,raw,1700000010),true);
  assert.equal(await verifySlack(s,t,sig,raw+" ",1700000010),false);
  assert.equal(await verifySlack(s,t,sig,raw,1700000301),false);
});
test("only explicit mention + 投稿 creates publish intent",()=>{
  const x=parseMention(env,body("<@UBOT> 投稿\n同じ型、違う表情。\nA new face."));
  assert.equal(x.kind,"publish");assert.equal(x.payload.caption,"同じ型、違う表情。\nA new face.");
  assert.equal(x.payload.requestMode,"dry_run");
  assert.equal(parseMention(env,body("<@UBOT> こんにちは")).kind,"help");
  assert.equal(parseMention(env,body("<@UBOT> 分析")).kind,"previous");
  assert.equal(parseMention(env,body("<@UBOT> 文案\n白い猫")).kind,"caption");
});
test("deny unauthorized channel, bot, thread, user and app",()=>{
  for(const extra of [{channel:"COTHER"},{user:"UOTHER"},{bot_id:"B1"},{thread_ts:"1.0"},{type:"message"}]){
    assert.equal(parseMention(env,body("<@UBOT> 投稿\nhello",extra)),null);
  }
  assert.equal(parseMention(env,{...body("<@UBOT> 投稿\nhello"),api_app_id:"AOTHER"}),null);
});
test("forbid nonliteral Slack mentions and empty caption",()=>{
  assert.throws(()=>parseMention(env,body("<@UBOT> 投稿\n<@UOTHER>")));
  assert.throws(()=>parseMention(env,body("<@UBOT> 投稿")));
});
test("JPEG metadata sanitization and invalid image rejection",()=>{
  // Minimal marker fixture: 1000x1000 SOF0, comment, SOS and EOI.
  const x=Uint8Array.from([255,216,255,254,0,5,65,66,67,255,192,0,8,8,3,232,3,232,1,255,218,0,2,255,217]);
  const out=sanitizeJPEG(x);
  assert.equal(out.ratio,1);
  assert.equal(out.bytes.length,x.length-7);
  assert.throws(()=>sanitizeJPEG(Uint8Array.from([1,2,3])));
});
test("missing counters are not zeros",()=>{
  assert.equal(counter({data:[{name:"reach",values:[{value:0}]}]},"reach"),0);
  assert.equal(counter({data:[]},"reach"),null);
});
test("unauthenticated webhook is rejected before any side effect",async()=>{
  const response=await worker.fetch(new Request("https://example.test/slack/events",{method:"POST",body:"{}"}),env,{});
  assert.equal(response.status,401);
});

test("free configuration has no automatic or billable fallback",async()=>{
  const {reserveAI}=await import("./worker.mjs");
  await assert.rejects(reserveAI({},1),/Free plan/);
  let count=0;
  const fake={FREE_PLAN_CONFIRMED:"true",AI:{},DB:{prepare(){return {bind(day,n,max){return {first:async()=>count+n<=max?{calls:count+=n}:null}}}}}};
  for(let i=0;i<20;i++)await reserveAI(fake,1);
  await assert.rejects(reserveAI(fake,1),/daily limit/);
  assert.equal(typeof worker.scheduled,"undefined");
});
test("over 5 files cannot be published",()=>{
  const files=Array.from({length:6},(_,i)=>({id:"F"+(i+1)}));
  assert.throws(()=>parseMention(env,body("<@UBOT> 投稿\n写真",{files})),/Invalid files/);
});
test("signed global shortcut with no api_app_id opens only the authorized modal",async()=>{
  const real=globalThis.fetch;
  const calls=[];
  globalThis.fetch=async(url,opts)=>{calls.push({url,body:JSON.parse(opts.body)});return new Response('{"ok":true}');};
  const e={...env,SLACK_SIGNING_SECRET:"fixture",SLACK_BOT_TOKEN:"fixture"};
  const make=payload=>{const raw=new URLSearchParams({payload:JSON.stringify(payload)}).toString(),t=String(Math.floor(Date.now()/1000)),sig="v0="+createHmac("sha256",e.SLACK_SIGNING_SECRET).update(`v0:${t}:${raw}`).digest("hex");return new Request("https://example.test/slack/interactivity",{method:"POST",body:raw,headers:{"content-type":"application/x-www-form-urlencoded","X-Slack-Request-Timestamp":t,"X-Slack-Signature":sig}});};
  const payload={type:"shortcut",callback_id:"ig_caption",team:{id:e.SLACK_TEAM_ID},user:{id:"UEXAMPLE"},trigger_id:"fixture"};
  try{let pending=[];const ctx={waitUntil(p){pending.push(p)}};
    for(const denied of [{...payload,user:{id:"UOTHER"}},{...payload,api_app_id:"AOTHER"},{...payload,team:{id:"TOTHER"}}])assert.equal((await worker.fetch(make(denied),e,ctx)).status,200);
    assert.equal(calls.length,0);
    assert.equal((await worker.fetch(make(payload),e,ctx)).status,200);await Promise.all(pending);
    assert.equal(calls.length,1);assert.ok(calls[0].url.endsWith("/views.open"));assert.equal(calls[0].body.view.callback_id,"ig_caption_form");
  }finally{globalThis.fetch=real;}
});
test("image base64 encoding retains full bytes across chunks",async()=>{
  const {base64JPEG}=await import("./worker.mjs");
  const bytes=Uint8Array.from({length:49155},(_,i)=>i%256);
  assert.equal(base64JPEG(bytes),Buffer.from(bytes).toString("base64"));
});
