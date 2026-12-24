import { createLobby } from './lobby.mjs';
const $=s=>document.querySelector(s);
const key=location.hash.slice(1)||sessionStorage.studioKey||'';
sessionStorage.studioKey=key;
history.replaceState(null,'',location.pathname);
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const titles={home:'总览',rooms:'AI 对战大厅',scenes:'教学工坊',decks:'牌表检查',replays:'教学回放',memory:'牌组记忆',help:'环境与帮助'};
const paths={
 decks:'M5 3h14v18H5z M8 8h8 M8 14l3 3 5-6',
 home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 scenes:'M8 3h12v16H8z M4 6v15h12 M14 8v6 M11 11h6',
 rooms:'M3 3l4 1 13 14-2 2L4 7z M14 20l6-6 M17 10l3-3 1-4-4 1-3 3 M10 17l-4 4-3-3 4-4 M4 14l6 6',
 replays:'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M10 8l6 4-6 4z',
 memory:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
 help:'M3 6h7 M15 6h6 M3 18h3 M11 18h10 M15 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0 M11 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0'
};
const icon=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const badge=k=>`<span class="symbol">${icon(k)}</span>`;
const panel=html=>`<div class="panel">${html}</div>`;
const head=(title,action='')=>`<div class="head"><h2>${title}</h2>${action}</div>`;
const button=(id,label)=>`<button class="link" data-go="${id}">${label}　›</button>`;
const quick=(id,info)=>`<button class="row" data-go="${id}">${badge(id)}<div><b>${titles[id]}</b><small>${info}</small></div><span class="chev">›</span></button>`;
const empty=(id,title,text,action='')=>`<div class="empty">${badge(id)}<h3>${title}</h3><p>${text}</p>${action}</div>`;
const notice=text=>{ $('#notice').textContent=text;$('#notice').hidden=!text; };
let current='home', data, rooms=[], generation=0;
$('nav').innerHTML=Object.keys(titles).map(k=>`<button data-go="${k}">${icon(k)}${titles[k]}</button>`).join('');
async function api(action,args={}){
  const res=await fetch('/api/'+action,{method:'POST',headers:{'X-Studio-Key':key,'Content-Type':'application/json'},body:JSON.stringify(args)});
  const value=await res.json();
  if(!res.ok)throw Error(value.error||'请从启动器重新打开管理中心');
  return value;
}
function sceneRows(items){
  return items.map(d=>`<div class="row">${badge('scenes')}<div><b>${esc(d.name)}</b><small>${d.mode==='exam'?'分席练习':'演示'}　·　${esc(d.saved)}</small></div><button data-scene="${esc(d.id)}">打开</button></div>`).join('')||
    empty('scenes','还没有保存的牌局','可以先打开示例，学会摆场后点「保存」。','<button data-scene="黑洞与神之宣告">试试黑洞与神之宣告</button>');
}
function home(){
  return $('#welcome').innerHTML+'<div class="grid"><div>'+head('最近保存',button('scenes','全部场景'))+
    panel(sceneRows(data.scenes.slice(0,3)))+'</div><div>'+head('快捷入口')+
    panel(quick('rooms',rooms.length?rooms.length+' 个活动房间':'选牌组、邀请模型、看对战')+quick('replays',data.replays.length+' 份回放可查看')+
      quick('decks','检查 YDK 数量、卡号和禁限')+quick('memory','查看三个模型的记忆库状态'))+'</div></div>'+
    `<p class="note">本机卡库　${data.cards.toLocaleString()} 张　 ·　游戏配置版本　${esc(data.version||'未知')}</p>`;
}
function library(){
  return '<p>在新标签页编辑，保存后回到这里即可继续使用。</p><div class="actions"><button class="primary" data-scene="blank">＋　新建牌局</button><button data-scene="黑洞与神之宣告">黑洞与神之宣告</button><button data-scene="救祓少女练习">救祓少女练习</button><button data-scene="">进入工坊</button></div>'+
    head('已保存场景 · '+data.scenes.length,'<input id="query" type="search" placeholder="搜索场景名称" aria-label="搜索场景名称">')+
    panel('<div id="results">'+sceneRows(data.scenes)+'</div>');
}
const lobby=createLobby({api,esc,icon});
function roomView(){return '<div id="lobby"></div>';}
function replayView(){
  return '<p class="note">仅列出已结束的工坊教学局。导入后在 MDPro3 的「观看回放」中播放。回放包含双方手牌。</p>'+
    panel(data.replays.map(r=>{
      const parts=r.id.split('-'),d=parts[1],t=parts[2];
      const date=d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6)+'  '+t.slice(0,2)+':'+t.slice(2,4)+':'+t.slice(4);
      const result=r.stopped?'已收题':r.winner==='a'?'A 方胜':r.winner==='b'?'B 方胜':r.winner==='draw'?'平局':'已终局';
      return `<div class="row">${badge('replays')}<div><b>${date}</b><small>${result}　·　第 ${esc(r.turn??'–')} 回合　·　${parts[3].slice(0,6)}</small></div><button data-replay="${esc(r.id)}">导入 MDPro3</button></div>`;
    }).join('')||empty('replays','还没有教学回放','在教学工坊中开始「无窗口练习」，终局或收题后再来这里导入。',button('scenes','前往教学工坊')));
}
function decks(){
  if(!data.cards)return empty('decks','还没有可用卡库','请在启动器中选择 MDPro3 目录并点「安装 / 更新」。');
  return head('检查本机 YDK')+
    '<p>对战默认无禁限。可选参考表只用于本次检查，不改变房间规则。最终判定以原生引擎为准。</p>'+
    '<div class="actions"><select id="rule" aria-label="参考禁限表"><option value="">无禁限（默认对战）</option>'+
    data.rules.map(r=>'<option>'+esc(r)+'</option>').join('')+
    '</select><input id="deck-file" aria-label="选择牌表" type="file" accept=".ydk"></div>'+
    '<div id="deck-result" role="status"></div><p class="note">仅在本机检查，不保存牌表。教学摆场可直接导入小牌组。</p>';
}
let checkId=0;
document.addEventListener('change',async e=>{
  if(!['deck-file','rule'].includes(e.target.id))return;
  const id=++checkId, file=$('#deck-file').files[0], out=$('#deck-result');
  out.textContent='';
  if(!file)return;
  try{
    if(!file.name.toLowerCase().endsWith('.ydk')||file.size>1024*1024)throw Error('请选择不超过 1 MB 的 .ydk 文件');
    const rule=$('#rule').value;
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    const {counts,issues,duplicates,sha256}=await api('check-deck',{text,rule});
    if(id!==checkId)return;
    out.innerHTML=head(issues.length?'发现 '+issues.length+' 项问题':'预检通过')+
      (!rule&&duplicates.some(d=>d.count>3)?'<p class="problem">同名卡超过 3 张，原生引擎可能拒绝此牌组。</p>':'')+
      panel('<div class="row">'+badge('decks')+'<div><b>主卡组 '+counts.deck+'　·　额外 '+counts.extra+'　·　副卡组 '+counts.side+'</b>'+
      issues.slice(0,20).map(v=>'<p>'+esc(v)+'</p>').join('')+(issues.length>20?'<p>仅列出前 20 项</p>':'')+
      '<p>重复卡（含同名异画）　'+(duplicates.map(d=>esc(d.name)+' × '+d.count).join('、')||'无')+'</p>'+
      '<small>对战牌序 SHA-256　<code>'+esc(sha256)+'</code></small></div></div>');
  }catch(err){if(id===checkId)out.textContent=err instanceof TypeError?'读取失败，请确认服务已连接且牌表为 UTF-8。':err.message;}
});
function memory(){
  return '<p class="note">仅检查每位模型的加密文件是否存在。管理中心不会读取密钥、解密经验或替模型决定打法。</p>'+
    panel(Object.entries(data.memory).map(([name,found])=>`<div class="row">${badge('memory')}<div><b>${esc(name)}</b><small>${found?'已找到记忆文件，未验证授权':'当前目录未找到记忆文件'}</small></div><button data-agent="${esc(name)}">复制接入提示</button></div>`).join(''))+
    head('使用前确认')+panel(`<div class="row"><div><b>${data.node?'已找到 Node.js':'未找到 Node.js'}</b><p>记忆工具建议使用 Node.js 24。请由主持人在独立终端按 DECK_MEMORY.md 配置授权。未启用记忆不影响教学。</p></div></div>`)+
    '<p class="note">同一系统账号下请妥善隔离各自的密钥。不能把密钥粘贴到对话或分享给对手。</p>';
}
function help(){
  const details=[
    ['安装与游戏更新','游戏更新后先保存场景并关闭服务，在启动器点「仅诊断」。资源不一致时点「安装 / 更新」，保留旧环境。需要独立确认窗口插件和对战服务的兼容性。'],
    ['备份存档与迁移','在启动器中关闭服务，再点「备份存档」保存 ZIP。点「迁移 / 恢复」选择备份或旧版「开始使用.exe」。只包含默认工坊的场景和已结束教学记录。'],
    ['如何接入 AI 对战','在大厅选好两份 YDK 和先攻方，创建房间。将对应的接管提示分别发给两个能在本机执行命令的模型对话。双方自行准备后才会发牌。不要分享管理中心网址。'],
    ['找不到回放','工坊教学回放需要先收题或正常结束。客户端自主进行的对局请在游戏内查看。若提示没有 Replay 目录，请在游戏根目录创建该文件夹。'],
    ['如何安全退出','先保存所有标签页中的场景，进行中的无窗口教学局需要先收题。然后在便携启动器点「关闭服务」，源码版也可从工坊的「操作说明」关闭。只关网页不会停止服务。']
  ];
  return head('本机环境')+panel(`<div class="row">${badge('help')}<div><b>游戏配置版本　${esc(data.version||'未知')}</b><p>已载入 ${data.cards.toLocaleString()} 张卡　·　${data.node?'已找到 Node.js':'未找到可选组件 Node.js'}</p></div></div>`)+
    head('使用帮助')+panel(details.map(([q,a])=>`<details><summary>${q}</summary><p>${a}</p></details>`).join(''));
}
async function show(page){
  if(page==='rooms'&&current==='rooms'&&$('#lobby'))return lobby.refresh();
  const id=++generation;
  current=page;
  $('h1').textContent=page==='home'?'管理中心':titles[page];
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.go===page?'page':'false'));
  const nav=$('nav');
  if(nav.scrollWidth>nav.clientWidth)nav.scrollLeft=$('nav [aria-current=page]').offsetLeft-nav.offsetLeft-10;
  notice('');
  $('#page').setAttribute('aria-busy','true');
  try{
    const [snapshot,live]=await Promise.all([page==='rooms'?null:api('center'),page==='home'?api('rooms'):null]);
    if(id!==generation)return;
    if(snapshot)data=snapshot;
    if(live)rooms=live.rooms;
    $('#page').innerHTML=({home,scenes:library,decks,rooms:roomView,replays:replayView,memory,help})[page]();
    if(page==='rooms')await lobby.mount($('#lobby'));
    else if(data?.issue)notice(data.issue);
    if(id!==generation)return;
    $('#state').textContent='本机已连接';
    $('#state').className='';
  }catch(e){
    if(id!==generation)return;
    $('#state').textContent='读取失败';$('#state').className='down';
    $('#page').textContent='请确认启动器中的服务正在运行，然后点击刷新。';
    notice(e.message);
  }finally{if(id===generation)$('#page').setAttribute('aria-busy','false');}
}
$('#refresh').onclick=()=>show(current);
document.addEventListener('input',e=>{
  if(e.target.id!=='query')return;
  const q=e.target.value.trim().toLowerCase();
  const hits=data.scenes.filter(d=>d.name.toLowerCase().includes(q));
  $('#results').innerHTML=hits.length||!q?sceneRows(hits):'<p class="empty">没有匹配的存档，请换个关键词。</p>';
});
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b)return;
  const {go,scene,replay,agent}=b.dataset;
  if(go){show(go);return;}
  if(scene!==undefined){
    if(!data.cards){notice('请在启动器中安装卡库后打开工坊。');return;}
    window.open('/?scene='+encodeURIComponent(scene)+'#'+key,'_blank','noopener');
    return;
  }
  try{
    if(replay){
      b.disabled=true;
      const r=await api('import-replay',{id:replay});
      if(!b.isConnected)return;
      b.textContent='已导入';
      notice('已导入 '+r.file+'。请在 MDPro3 中点「观看回放」。');
    }
    if(agent){
      await navigator.clipboard.writeText('你是 '+agent+'。请按 DECK_MEMORY.md 只使用自己已获授权的牌组记忆。按本局牌表、规则和先后攻检索，缺少授权时不要读取其他模型的文件。记忆只供参考，遇到对手新动作、抽牌或候选变化时重新判断，不自动提交。');
      notice('已复制 '+agent+' 的提示，请发给对应控制端。');
    }
  }catch(err){notice(err.message);}
  finally{b.disabled=false;}
});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&current!=='decks'&&!$('#query')?.value)show(current);});
setInterval(()=>{if(current==='rooms'&&!document.hidden)lobby.refresh();},2500);
show('home');
