import { normalize, put, parseYdk, zoneIssue } from './scene.mjs';

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const shapes = {
  expand:'M9 4H4v5 M15 4h5v5 M4 15v5h5 M15 20h5v-5',
  plus:'M12 5v14 M5 12h14', close:'m6 6 12 12M18 6 6 18', caret:'m6 9 6 6 6-6',
  pencil:'M4 16 16 4l4 4L8 20H4z M14 6l4 4', search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M16 16l6 6',
  redo:'m16 4 5 5-5 5 M21 9H9a6 6 0 0 0 0 12', undo:'m8 4-5 5 5 5 M3 9h12a6 6 0 0 1 0 12',
  save:'M4 3h13l4 4v14H3V3z M7 3v6h9V3 M7 21v-8h10v8', folder:'M2 6V4h8l3 3h9v3M2 6v14h18l2-10H5l-3 10',
  play:'M6 3v18l14-9z', cards:'M3 16 1 5l9-2 M7 20 5 7l9-2 M10 8h11v14H10z M15.5 12l2 3-2 3-2-3z',
  sliders:'M3 6h4m4 0h10M3 17h10m4 0h4 M11 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 5 2l-2 2v1M12 17v.2',
  check:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5', hand:'M5 19 1 8l4-2M9 18 7 5l5-1M13 4h9v15h-9z',
  stack:'m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5', trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
  upload:'M12 16V3m-5 5 5-5 5 5M3 15v6h18v-6', download:'M12 3v13m-5-5 5 5 5-5M3 15v6h18v-6',
  grave:'M3 21h18 M5 21V10a7 7 0 1 1 14 0v11 M9 12h6 M12 9v7',
  banished:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M5 5l14 14',
  extra:'M12 1 15 9 23 12 15 15 12 23 9 15 1 12 9 9z', mark:'M5 3h14v18H5zM9 7h6M9 11h6M9 15h3',
  copy:'M8 8h13v13H8z M16 5V2H2v14h3', arrow:'M12 4v16M5 11l7-7 7 7'
};
const icon = (k,w=17) => `<svg aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="${k==='play'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${shapes[k]}"/></svg>`;
for(const el of document.querySelectorAll('[data-icon]')) el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon));
const entry = new URLSearchParams(location.search).get('scene');
const key = location.hash.slice(1) || sessionStorage.studioKey || '';
sessionStorage.studioKey = key;
$('#center').onclick=()=>window.open('/center#'+key,'_blank','noopener');
history.replaceState(null,'',location.pathname);
async function api(action, data={}) {
  const res=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Key':key},body:JSON.stringify(data)});
  const obj=await res.json();
  if (!res.ok) throw Error(obj.error || '请从本机启动窗口重新打开工坊');
  return obj;
}

const labels={hand:'手牌',deck:'主卡组',extra:'额外卡组',monsters:'怪兽区',spells:'魔陷区',grave:'墓地',banished:'除外区'};
const piles=['hand','deck','grave','banished','extra'];
const positions={attack:'攻击',defense:'守备',set:'里侧守备',down:'里侧',up:'表侧'};
const races='战士 魔法师 天使 恶魔 不死 机械 水 炎 岩石 鸟兽 植物 昆虫 雷 龙 兽 兽战士 恐龙 鱼 海龙 爬虫类 念动力 幻神兽 创造神 幻龙 电子界 幻想魔'.split(' ');
const attrs='地水炎风光暗神';
const favorites=[89631139,46986414,38033121,74677422,14558127,83764718,53129443,41420027,44095762,37343995,42741437,197042,23995346,70781052,1225009,16474916,55144522,5318639,24094653,15025844,77913594];
const classic={mode:'demo',seed:12345,
  a:{hand:[53129443,83764718,24094653], monsters:[{card:89631139,slot:2},{card:15025844,slot:0,position:'defense'}],
    spells:[{card:44095762,slot:3}],grave:[70781052],deck:[46986414,89631139,55144522,89631139,5318639],extra:[23995346]},
  b:{hand:[14558127,55144522,5318639],monsters:[{card:46986414,slot:3},{card:38033121,slot:1}],
    spells:[{card:41420027,slot:2}],grave:[91152256],deck:[83764718,15025844,74677422,46986414,91152256]}};
const cards=new Map(), examples={}, undo=[], redo=[];
let scene, title, chosen, side='a', drag, type=0, filters={}, matches=[], shown=0, ydkSide;
const dialog=$('#dialog'), duel=$('#duel');
const quick=$('#quick'), quickZone=$('#quickZone');
for(const z of piles)for(const s of ['a','b']){
  quickZone.add(new Option((s==='a'?'A 我方':'B 对方')+' · '+labels[z],s+'.'+z));
}
const adding=()=>quick.getAttribute('aria-pressed')==='true';
function setQuick(active) {
  quick.setAttribute('aria-pressed',String(active));
  quick.textContent=active?'结束连放':'连续添加';
  quickZone.parentElement.classList.toggle('active',active);
  quickZone.className=quickZone.value[0];
  if(active)side=quickZone.value[0];
  select(null);
}
quick.onclick=()=>setQuick(!adding());
quickZone.className='a';
quickZone.onchange=()=>{
  quickZone.className=quickZone.value[0];
  if(adding())setQuick(true);
};
const seat=s=>s==='a'?'A':'B';
const zoneCode=(z,i)=>z==='monsters'?'M'+i:z==='spells'?(i===5?'场地':'S'+i):labels[z];
const arr=src=>scene[src.side][src.zone];
const item=src=>src.card?src:arr(src)[src.index];
const card=src=>cards.get(item(src).card);
const art=(n,cls='')=>`<img class="${cls}" src="/art/${n}" draggable="false" alt="">`;
document.addEventListener('error',e=>{ if(e.target.tagName==='IMG') e.target.classList.add('missing'); },true);
function color(t) {
  return t&2?'spell':t&4?'trap':t&0x4000000?'link':t&0x800000?'xyz':t&0x2000?'synchro':t&64?'fusion':t&16?'normal':'effect';
}
function kind(t) {
  if (t&1) return (t&0x4000000?'连接':t&0x800000?'超量':t&0x2000?'同调':t&64?'融合':t&128?'仪式':t&16?'通常':'效果')+'怪兽';
  return (t&0x80000?'场地':t&0x10000?'速攻':t&0x20000?'永续':t&0x40000?'装备':t&0x100000?'反击':t&128?'仪式':'通常')+(t&2?'魔法':'陷阱');
}
const frame=(c,body='')=>`<span class="art ${color(c.type)}">${art(c.id)}${body}</span>`;
function notify(message,bad=false) {
  const box=$('#toast');
  box.textContent=message; box.className=bad?'bad':''; box.hidden=false;
  clearTimeout(notify.timer);
  notify.timer=setTimeout(()=>box.hidden=true,bad?5000:1650);
}
function error(e) {
  const box=dialog.open?dialog.querySelector('.error'):duel.open?duel.querySelector('.error'):null;
  if (box) box.textContent=e.message;
  else notify(e.message,true);
}
const attempt=fn=>{try{return fn()}catch(e){error(e)}};
function modal(name,content) {
  dialog.innerHTML=`<div class="modal-head"><h2>${esc(name)}</h2><button class="icon" data-close title="关闭">${icon('close')}</button></div>${content}<div class="error" role="alert"></div>`;
  if(!dialog.open) dialog.showModal();
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();
}
function remember() {
  undo.push({scene,title,side}); if(undo.length>60)undo.shift();
  redo.length=0;
}
function apply(next, selection=chosen, name=title) {
  next=normalize(next,cards);
  remember(); scene=next; title=name; chosen=selection;
  if(chosen?.side)side=chosen.side;
  render();
}
function back(stack,other) {
  if (!stack.length || duel.open) return;
  other.push({scene,title,side});
  ({scene,title,side}=stack.pop());
  chosen=null;render();
}
function persist() {
  try{sessionStorage.scene=JSON.stringify({scene,title,side})}catch{}
}
function render() {
  $('#title').innerHTML=`<strong>${esc(title)}</strong>${icon('pencil',14)}`;
  $('#undo').disabled=!undo.length; $('#redo').disabled=!redo.length;
  $('#toast').hidden=true;
  board();inspect();persist();
}
function select(src) {
  chosen=src;
  $('#toast').hidden=true;
  if(src?.side)side=src.side;
  board();inspect();
}
function place(src,dest,repeat=false) {
  if (!src) return notify('请先从卡片库选择一张卡，或拖入卡片');
  const moved=put(scene,cards,src,dest);
  const {side:s,zone:z,slot}=dest;
  const rows=moved[s][z];
  const index=slot===undefined?rows.length-1:rows.findIndex(r=>r.slot===slot);
  apply(moved,repeat && src.card?src:{side:s,zone:z,index});
  notify(`${cards.get(rows[index].card).name} → ${seat(s)} 方 · ${zoneCode(z,slot)}${slot===undefined?'（'+rows.length+' 张）':''}`);
}
function changeRow(src,patch) {
  const next=structuredClone(scene);
  Object.assign(next[src.side][src.zone][src.index],patch);
  apply(next,src);
}
function remove(src) {
  const next=structuredClone(scene);
  const [removed]=next[src.side][src.zone].splice(src.index,1);
  apply(next,null);
  if(dialog.open)return;
  const name=cards.get(removed.card).name;
  const tips=$('#details .tips');
  tips.innerHTML=`${art(removed.card)}<h3>已删除「${esc(name)}」</h3>
    <p>${seat(src.side)} 方 · ${zoneCode(src.zone,removed.slot)}</p>
    <button id="restoreCard">${icon('undo',20)} 撤销删除</button>`;
  $('#restoreCard').onclick=()=>{back(undo,redo);select(src)};
}
function addCards() {
  const dest=$('#cards');
  const more=matches.slice(shown,shown+48);
  dest.insertAdjacentHTML('beforeend',more.map(c=>`<button class="lib-card" data-lib="${c.id}" draggable="true" title="${esc(c.name)} · ${c.id}">${frame(c)}<span>${esc(c.name)}</span></button>`).join(''));
  shown+=more.length;
  if(!shown)dest.innerHTML='<div class="empty">未找到匹配的卡片<p>试试卡名片段或调整筛选</p><button id="clearSearch">清空搜索与筛选</button></div>';
  markLibrary();
}
function markLibrary() {
  for(const el of document.querySelectorAll('[data-lib]')) el.classList.toggle('picked',+el.dataset.lib===chosen?.card);
}
function search() {
  const q=$('#search').value.trim().toLowerCase();
  const pref=[],rest=[],exact=[];
  for(const c of cards.values()){
    if(type && !(c.type&type))continue;
    if(filters.attribute && c.attribute!==+filters.attribute || filters.level && (c.level&255)!==+filters.level || filters.race && c.race!==+filters.race)continue;
    if(q && (c.name.toLowerCase()===q || c.id==q))exact.push(c);
    else if(!q || c.name.toLowerCase().includes(q)|| String(c.id).includes(q))pref.push(c);
    else if(c.desc?.toLowerCase().includes(q))rest.push(c);
  }
  matches=exact.concat(pref,rest); shown=0;
  $('#count').textContent=matches.length.toLocaleString('en-US')+' 张';
  $('#cards').replaceChildren();$('#cards').scrollTop=0;
  $('#filter').classList.toggle('active',Object.values(filters).some(Boolean));
  addCards();
}
$('#search').oninput=search;
$('#cards').onscroll=e=>{const el=e.target;if(shown<matches.length && el.scrollTop+el.clientHeight>=el.scrollHeight-200)addCards()};
$('#cards').onclick=e=>attempt(()=>{
  if(e.target.id==='clearSearch'){
    filters={};$('#search').value='';$('#types button').click();$('#search').focus();return;
  }
  const el=e.target.closest('[data-lib]');
  if(!el)return;
  const src={card:+el.dataset.lib};
  if(!adding())return select(src);
  const [side,zone]=quickZone.value.split('.');
  place(src,{side,zone},true);
});
$('#types').onclick=e=>{
  if(!e.target.dataset.type)return;
  type=+e.target.dataset.type;
  for(const b of $('#types').children)b.classList.toggle('on',b===e.target);
  search();
};
$('#filter').onclick=()=>{
  const row=(k,name,values)=>`<label>${name}<select id="${k}"><option value="">不限</option>${values.map((v,i)=>`<option value="${k==='level'?i+1:2**i}">${v}</option>`).join('')}</select></label>`;
  modal('卡片筛选',`<div class="form">${row('attribute','属性',[...attrs])}${row('race','种族',races)}${row('level','等级 / 阶级 / 连接值',Array.from({length:13},(_,i)=>i+1))}</div>
  <div class="actions"><button id="reset">重置筛选</button><button class="primary" id="use">应用筛选</button></div>`);
  for(const k of Object.keys(filters))$('#'+k).value=filters[k];
  $('#reset').onclick=()=>{filters={};search();dialog.close()};
  $('#use').onclick=()=>{filters={attribute:$('#attribute').value,race:$('#race').value,level:$('#level').value};search();dialog.close()};
};

const ref=s=>[s.side,s.zone,s.index].join('.');
const parseRef=s=>{const [side,zone,n]=s.split('.');return {side,zone,index:+n}};
const destOf=el=>{
  const [s,z,n]=el.dataset.dest.split('.');
  const d={side:s,zone:z};
  if(n!==undefined)d.slot=+n;
  if(el.hasAttribute('data-shared') && (drag?.side||side)==='b'){d.side='b';d.slot=11-d.slot}
  return d;
};
function issue(src,{side:s,zone:z,slot}) {
  const invalid=zoneIssue(card(src),z,slot);
  if(invalid)return invalid;
  if(slot===undefined && scene[s][z].length>=255 && !(src.side===s && src.zone===z))return '此区域已满';
}
function showTargets(src) {
  const fast=adding() && !drag;
  for(const el of $('#table').querySelectorAll('[data-dest]')){
    const target=destOf(el);
    const active=fast && el.dataset.dest===quickZone.value;
    const invalid=src && !fast && (el.hasAttribute('data-src') || issue(src,target));
    el.classList.toggle('blocked',!!invalid);
    el.classList.toggle('ready',!!src && !fast && !invalid);
    el.classList.toggle('receiving',active);
    if(el.hasAttribute('data-shared'))el.querySelector('small').textContent=src&&!fast?seat(target.side)+' · M'+target.slot:'额外怪兽';
  }
  $('#hint').textContent=fast?'点卡片加入 '+quickZone.selectedOptions[0].text+'，按 Esc 结束'
    : !scene.a.deck.length||!scene.b.deck.length?'有一方主卡组为空。要跨回合，请给双方留牌。'
    : src?.card?'点空位放置，按住 Shift 可连续放同一张卡'
    : src?'点空位换区，点攻守标记切换表示形式，Delete 删除'
    : '按 / 查牌，点选或拖动卡片放置';
}
const chosenAt=src=>chosen?.zone && ref(chosen)===ref(src)?' selected':'';
function player(s) {
  const p=scene[s];
  return `<div class="player ${s}">
    <button class="identity" data-life="${s}" title="编辑 ${seat(s)} 方生命值">
    <span class="badge">${seat(s)}</span><span><b>${s==='a'?'我方':'对方'}</b><small>${s==='a'?'先攻':'后攻'}</small>
    <span class="life"><small>LP</small> ${p.lp}</span><i><i style="width:${Math.min(p.lp/80,100)}%"></i></i></span></button>
    <div class="hand" data-dest="${s}.hand"><button class="hand-label" data-pile="${s}.hand">手牌 <b>${p.hand.length}</b></button>
      <div class="fans">${p.hand.map((r,index)=>{
        const from={side:s,zone:'hand',index}, c=card(from);
        return `<button draggable="true" data-src="${ref(from)}" class="hand-card${chosenAt(from)}" title="${esc(c.name)}">${frame(c)}</button>`
      }).join('')}</div>
      <button class="add" data-add="${s}.hand" title="${!chosen||adding()?'连续添加到':'放入'}${seat(s)}方手牌">${icon('plus')}</button>
    </div>
    <button class="deckIn" title="为${seat(s)}方导入 YDK 牌表" data-ydk="${s}">${icon('upload',19)}导入牌组</button>
  </div>`;
}
function pile(s,z) {
  const rows=scene[s][z], n=rows.length, mark=z==='deck'?'stack':z;
  const visible=n && z!=='deck' && z!=='extra';
  return `<button class="pile ${s} ${n?'full':''}" data-dest="${s}.${z}" data-pile="${s}.${z}" title="${seat(s)} 方 · ${labels[z]} ${n} 张">
    ${visible?art(rows.at(-1).card):''}<span>${icon(mark,19)}${z==='extra'?'额外':z==='deck'?'卡组':z==='banished'?'除外':labels[z]}</span><b>${n}</b></button>`;
}
function forms(c,z) {
  return {monsters:c.type&0x4000000?['attack']:['attack','defense','set'],spells:['down','up'],extra:['down','up'],banished:['up','down']}[z];
}
function slot(s,z,i,shared=false) {
  if(shared && scene.b.monsters.some(r=>r.slot===11-i)){s='b';i=11-i}
  const pos=scene[s][z].findIndex(r=>r.slot===i);
  const from={side:s,zone:z,index:pos};
  const name=shared?'额外怪兽区':zoneCode(z,i);
  const drop=`data-dest="${s}.${z}.${i}"`;
  if(pos<0)return `<button class="slot ${s} ${shared?'shared':''}" ${drop} ${shared?'data-shared':''} title="${shared?'额外怪兽区 · 按右侧席位放置':seat(s)+' 方 · '+name}">
    ${icon('plus',16)}<small>${shared?'额外怪兽':name}</small></button>`;
  const r=item(from), c=card(from);
  const state={attack:'攻',defense:'守',set:'盖',down:'盖',up:'表'}[r.position];
  return `<button class="slot filled ${s}${chosenAt(from)}" ${drop} data-src="${ref(from)}" draggable="true" title="${seat(s)} 方 · ${zoneCode(z,i)} · ${esc(c.name)} · ${positions[r.position]}">
    ${frame(c,`<b class="state ${r.position}" ${forms(c,z).length>1?'data-cycle title="点击切换表示形式"':''}>${state}</b><small>${esc(c.name)}</small>`)}</button>`;
}
function field(s,z) {
  const outer=z==='monsters'?[slot(s,'spells',5),pile(s,'grave')]:[pile(s,'extra'),pile(s,'deck')];
  const row=[outer[0],...[0,1,2,3,4].map(i=>slot(s,z,i)),outer[1]];
  return (s==='a'?row:row.reverse()).join('');
}
function board() {
  const offsets=[...document.querySelectorAll('.fans')].map(el=>el.scrollLeft);
  $('#table').innerHTML=player('b')+`<section class="mat">
  <svg class="sigil" viewBox="0 0 500 500" fill="none" stroke="currentColor" aria-hidden="true">
  <circle cx="250" cy="250" r="243"/><circle cx="250" cy="250" r="213"/><circle cx="250" cy="250" r="230" stroke-dasharray="1 8" stroke-width="9"/>
  <path d="M250 8 459 371H41ZM250 492 459 129H41Z M250 36 464 250 250 464 36 250Z M250 99 401 250 250 401 99 250Z"/><circle cx="250" cy="250" r="108"/></svg>
  <div class="grid">
  ${field('b','spells')}${field('b','monsters')}
  ${pile('b','banished')}<i></i>${slot('a','monsters',5,true)}
  <div class="emblem">${icon('extra',27)}</div>${slot('a','monsters',6,true)}<i></i>${pile('a','banished')}
  ${field('a','monsters')}${field('a','spells')}
  </div></section>`+player('a');
  document.querySelectorAll('.fans').forEach((el,i)=>{
    el.scrollLeft=adding() && el.closest('.hand').dataset.dest===quickZone.value?el.scrollWidth:offsets[i]||0;
    const visible=el.querySelector('.selected');
    if(visible)visible.scrollIntoView({block:'nearest',inline:'nearest'});
  });
}
function inspect() {
  markLibrary();
  showTargets(chosen);
  const box=$('#details');
  if(!chosen) {
    box.innerHTML=`<div class="caption"><span>${icon('mark')} ${adding()?'连续添加':'快速摆场'}</span></div>
      <div class="tips">${icon('cards',38)}<h3>${adding()?quickZone.selectedOptions[0].text:'从左侧卡片库选卡'}</h3>
      <p>${adding()?'点击卡图就能添加一张，再点可加入同名卡。按 Esc 或点「结束连放」退出。':'先点卡片，再点空位。也可以直接拖到双方的手牌、牌堆或场上。'}</p>
      <p>从已有牌组抽取手牌时，点「卡组」再选「拿到手牌」，会扣除原卡。</p></div>`;
    return;
  }
  const c=card(chosen), row=item(chosen), m=c.type&1;
  const attr=attrs[Math.log2(c.attribute)], race=races[Math.log2(c.race)];
  const level=c.level&255, link=c.type&0x4000000;
  const opts=forms(c,chosen.zone);
  const code=String(c.id).padStart(8,'0');
  const placeName=chosen.zone?seat(chosen.side)+' 方 · '+zoneCode(chosen.zone,row.slot):'卡片详情';
  box.innerHTML=`<div class="caption"><span>${icon('mark')} ${placeName}</span><button class="flat code" id="copy" title="复制卡号">${code} ${icon('copy',17)}</button></div>
    <button class="portrait ${color(c.type)}" draggable="true" data-current title="点击放大卡图和卡文">${art(c.id)}<span>${esc(kind(c.type))}</span>${icon('expand',24)}</button>
    <div class="desc"><h2>${esc(c.name)}</h2>
    ${m?`<div class="traits"><span>${attr||''}属性</span><i></i>${race||'未知'}族<i></i><b>${link?'LINK ':c.type&0x800000?'阶级 ':'★ '}${level}</b></div>
    <div class="power"><span>ATK <b>${c.atk<0?'?':c.atk}</b></span><span>DEF <b>${link?'—':c.def<0?'?':c.def}</b></span></div>`:''}
    <p>${esc(c.desc||'暂无效果说明').replaceAll('\r','')}</p></div>
    <div class="placement">
    ${chosen.zone?`<div class="card-actions">
      <button id="duplicate" title="复制为待放置卡片">${icon('copy',20)}复制卡片</button>
      <button class="danger" id="remove" title="从当前牌局删除这张卡">${icon('trash',21)}删除卡片</button></div>
      ${opts?`<div class="tabs">${opts.map(p=>`<button data-position="${p}" class="${row.position===p?'on':''}">${positions[p]}</button>`).join('')}</div>`:''}
      ${m?`<label class="proper"><input id="proper" type="checkbox" ${row.proper?'checked':''}> 已正规出场</label>`:''}`:''}
      ${adding()?`<div class="row quick-info">${icon('check')} 已加入 ${quickZone.selectedOptions[0].text}</div><button id="stopQuick">结束连放 · Esc</button>`:`<div class="row"><b>${chosen.zone?'移动到':'添加到'}</b>
      <div class="tabs sides">${['a','b'].map(s=>`<button class="${s} ${side===s?'on':''}" data-side="${s}">${seat(s)} ${s==='a'?'我方':'对方'}</button>`).join('')}</div></div>
      <div class="destinations">${piles.map(z=>`<button data-to="${z}">${icon(z==='deck'?'stack':z,18)}${z==='extra'?'额外':z==='deck'?'卡组':labels[z]}</button>`).join('')}<button id="toField">${icon('plus',18)}场上</button></div>`}
    </div>`;
  $('#copy').onclick=()=>copy(code);
  $('[data-current]').onclick=()=>modal(kind(c.type)+' · '+code,
    `<div class="card-reader">${art(c.id)}${box.querySelector('.desc').outerHTML}</div>`);
  if(adding()){
    $('#stopQuick').onclick=()=>setQuick(false);
    return;
  }
  box.querySelectorAll('[data-side]').forEach(el=>el.onclick=()=>{side=el.dataset.side;inspect()});
  box.querySelectorAll('[data-to]').forEach(el=>{
    const dest={side,zone:el.dataset.to};
    const problem=issue(chosen,dest);
    if(problem){el.disabled=true;el.title=problem}
    else el.onclick=e=>attempt(()=>place(chosen,dest,e.shiftKey));
  });
  $('#toField').onclick=()=>chooseSlot();
  if(!chosen.zone)return;
  $('#duplicate').onclick=()=>{select({card:c.id});notify('已复制，请选择新位置')};
  $('#remove').onclick=()=>remove(chosen);
  if($('#proper'))$('#proper').onchange=e=>changeRow(chosen,{proper:e.target.checked});
  box.querySelectorAll('[data-position]').forEach(el=>el.onclick=()=>changeRow(chosen,{position:el.dataset.position}));
}
function chooseSlot() {
  const c=card(chosen);
  const empty=(z,n)=>Array.from({length:n},(_,i)=>{
    const disabled=scene[side][z].some(r=>r.slot===i) || z==='monsters' && i>=5 && scene[side==='a'?'b':'a'][z].some(r=>r.slot===11-i);
    return `<button ${disabled?'disabled':''} data-slot="${z}.${i}">${zoneCode(z,i)}</button>`;
  }).join('');
  modal('放置到 '+seat(side)+' 方场上',`<p>${esc(c.name)} · 按该席位自身视角编号</p>
    ${c.type&1?`<h3>怪兽区</h3><div class="row">${empty('monsters',7)}</div>`:''}
    <h3>魔法与陷阱区</h3><div class="row">${empty('spells',c.type&0x80000?6:5)}</div>`);
  dialog.querySelectorAll('[data-slot]').forEach(el=>el.onclick=()=>attempt(()=>{
    const [zone,i]=el.dataset.slot.split('.');
    place(chosen,{side,zone,slot:+i});dialog.close();
  }));
}
function pickPile(s,z) {
  const deck=z==='deck', heading=seat(s)+' 方 · '+labels[z];
  modal(heading,`<label class="search">${icon('search')}<input type="search" id="pileSearch" aria-label="在当前区域搜索" placeholder="在${labels[z]}中搜索卡名或卡号" autocomplete="off"></label>
  <div class="pile-feedback"><p id="pileNotice" role="status">点击卡名可回到牌桌换区。${deck?'牌顶是下一张要抽的牌。':''}</p>
    <button id="restorePile" hidden>${icon('undo',19)} 撤销删除</button></div>
  <div class="pile-list"></div>
  <div class="actions">${deck||z==='extra'?'<button id="importDeck">导入 YDK</button>':''}
  ${chosen?`<button class="primary" id="insert">${chosen.card?'加入':'移入'} · ${esc(card(chosen).name)}</button>`:''}</div>`);
  if($('#insert'))$('#insert').onclick=()=>attempt(()=>{place(chosen,{side:s,zone:z});dialog.close()});
  if($('#importDeck'))$('#importDeck').onclick=()=>loadDeck(s);
  const list=dialog.querySelector('.pile-list'), input=$('#pileSearch');
  function refresh(scroll=0) {
    const rows=scene[s][z], q=input.value.trim().toLowerCase();
    let count=0;
    list.innerHTML=rows.map((r,index)=>{
      const c=cards.get(r.card), code=String(c.id).padStart(8,'0');
      if(q && !c.name.toLowerCase().includes(q) && !code.includes(q))return '';
      count++;
      const top=index===rows.length-1;
      const pos=deck?(top?'牌顶':index===0?'牌底':'第 '+(rows.length-index)+' 张'):positions[r.position]||labels[z];
      return `<div class="pile-row" data-index="${index}">
      <button class="flat" data-pick="${index}" title="${esc(c.name)}">${art(c.id)}<span>${esc(c.name)}<small>${pos} · ${code}</small></span></button>
      ${deck?`<button data-take="${index}">拿到手牌</button><button data-top="${index}" ${top?'disabled':''}>置顶</button>`:''}
      <button class="icon" data-sort="${index}" data-dir="1" title="上移一位" ${top?'disabled':''}>${icon('arrow')}</button>
      <button class="icon down" data-sort="${index}" data-dir="-1" title="下移一位" ${!index?'disabled':''}>${icon('arrow')}</button>
      <button class="danger" data-trash="${index}" aria-label="删除第 ${rows.length-index} 张卡 ${esc(c.name)}">${icon('trash',20)}删除</button></div>`;
    }).reverse().join('') || `<div class="empty">${rows.length?'没有匹配的卡片':'此区域还没有卡片'}</div>`;
    dialog.querySelector('h2').textContent=heading+'（'+(q?count+'/':'')+rows.length+'）';
    list.scrollTop=scroll;
  }
  const restore=$('#restorePile');
  restore.onclick=()=>{
    back(undo,redo);
    restore.hidden=true;
    $('#pileNotice').textContent='已恢复到删除前的位置';
    refresh(list.scrollTop);
  };
  list.onclick=e=>attempt(()=>{
    const b=e.target.closest('button');
    if(!b)return;
    const d=b.dataset, index=+b.parentElement.dataset.index, src={side:s,zone:z,index};
    if(d.pick!==undefined){select(src);dialog.close();return}
    const name=card(src).name;
    if(d.sort!==undefined){
      const next=structuredClone(scene), pile=next[s][z], m=index+(+d.dir);
      [pile[m],pile[index]]=[pile[index],pile[m]];
      apply(next,null);
    }else if(d.trash!==undefined){
      if(e.detail>1)return;
      remove(src);
    }else if(d.take!==undefined || d.top!==undefined)
      apply(put(scene,cards,src,{side:s,zone:d.take!==undefined?'hand':'deck'}),null);
    $('#insert')?.remove();
    restore.hidden=d.trash===undefined;
    dialog.querySelector('.error').textContent='';
    $('#pileNotice').textContent=d.take!==undefined
      ? seat(s)+' 方手牌共 '+scene[s].hand.length+' 张，已加入「'+name+'」'
      : '已'+(b.title||b.textContent)+' · '+name;
    refresh(list.scrollTop);
  });
  input.oninput=()=>refresh();
  if(scene[s][z].length>6){list.classList.add('long');input.focus()}
  refresh();
}

function loadDeck(s) {
  ydkSide=s; $('#ydkFile').click();
}
$('#table').onclick=e=>attempt(()=>{
  const b=e.target.closest('button');
  if(!b)return;
  const d=b.dataset;
  if(adding() && !d.add)setQuick(false);
  if(d.src){
    const src=parseRef(d.src);
    if(!e.target.closest('[data-cycle]'))return select(src);
    const opts=forms(card(src),src.zone);
    changeRow(src,{position:opts[(opts.indexOf(item(src).position)+1)%opts.length]});
  }
  else if(d.life)settings(d.life);
  else if(d.ydk)loadDeck(d.ydk);
  else if(d.pile)pickPile(...d.pile.split('.'));
  else if(d.add){
    if(chosen && !adding())place(chosen,{side:d.add[0],zone:'hand'},e.shiftKey);
    else {quickZone.value=d.add;setQuick(true)}
  }else if(d.dest)place(chosen,destOf(b),e.shiftKey);
});
document.addEventListener('dragstart',e=>{
  const el=e.target.closest('[draggable=true]');
  if(!el)return;
  drag=el.dataset.src?parseRef(el.dataset.src):el.dataset.lib?{card:+el.dataset.lib}:chosen;
  showTargets(drag);
  e.dataTransfer.effectAllowed=drag.card?'copy':'move';
  e.dataTransfer.setData('text/plain',card(drag).name);
});
$('#table').ondragover=e=>{
  const target=e.target.closest('[data-dest]');
  if(target && drag && !target.classList.contains('blocked')){e.preventDefault();target.classList.add('over')}
};
$('#table').ondragleave=e=>e.target.closest('[data-dest]')?.classList.remove('over');
function endDrag(){
  drag=null;
  document.querySelectorAll('.over').forEach(el=>el.classList.remove('over'));
  showTargets(chosen);
}
document.addEventListener('dragend',endDrag);
$('#table').ondrop=e=>{
  e.preventDefault();
  const target=e.target.closest('[data-dest]');
  if(target&&drag&&!target.classList.contains('blocked'))attempt(()=>{
    const dest=destOf(target);
    if(adding())setQuick(false);
    place(drag,dest,e.shiftKey);
  });
  endDrag();
};
$('#undo').onclick=()=>back(undo,redo);
$('#redo').onclick=()=>back(redo,undo);
document.onkeydown=e=>{
  if(dialog.open || duel.open || e.isComposing)return;
  if(e.ctrlKey && e.key.toLowerCase()==='s'){e.preventDefault();$('#save').click();return}
  if(e.key==='Escape' && adding()){e.preventDefault();setQuick(false);return}
  if(e.target.matches('input,select,textarea'))return;
  if(e.key==='/' && !e.ctrlKey && !e.altKey){e.preventDefault();$('#search').select();return}
  if(e.ctrlKey && ['z','y'].includes(e.key.toLowerCase())){
    e.preventDefault();(e.key.toLowerCase()==='y'||e.shiftKey?$('#redo'):$('#undo')).click();
  }
  if(e.key==='Delete' && chosen?.zone)remove(chosen);
  if(e.key==='Escape')select(null);
};
function nameField() {return `<label>牌局名称<input id="name" value="${esc(title)}" maxlength="60"></label>`}
function settings(focus) {
  modal('牌局设置',`<div class="form">${nameField()}
    <label>A 方 LP<input id="a" type="number" min="1" value="${scene.a.lp}"></label>
    <label>B 方 LP<input id="b" type="number" min="1" value="${scene.b.lp}"></label>
    </div>
    <p>从 A 方主要阶段 1 开始，允许首回合攻击。双方手牌按摆场载入。想跨回合演示，请为双方主卡组留出可抽的牌。</p>
    <div class="actions"><button class="primary" id="apply">确定</button></div>`);
  if(focus)$('#'+focus).select();
  $('#apply').onclick=()=>attempt(()=>{
    const next=structuredClone(scene);
    for (const s of 'ab')next[s].lp=Number($('#'+s).value);
    apply(next,chosen,$('#name').value.trim()||'未命名牌局');dialog.close();
  });
}
$('#mode').onclick=()=>settings();
$('#title').onclick=()=>settings('name');
$('#new').onclick=()=>{
  if(adding())setQuick(false);
  apply({a:{},b:{},mode:'demo'},null,'未命名牌局');
  side='a';notify('已新建空白牌桌，可撤销返回');
};
function openScene(doc) {
  if(adding())setQuick(false);
  apply(doc.scene,null,doc.name);
  side='a';dialog.close();notify('已打开 '+doc.name);
}
$('#open').onclick=async()=>{
  try{
    const {items}=await api('saved');
    const docs=Object.entries(examples).map(([name,scene])=>({name,scene})).concat(items);
    const row=(d,i)=>`<button class="file" data-doc="${i}">${icon('cards',21)}<span>${esc(d.name)}<small>${d.saved?esc(d.saved):'示例牌局'}</small></span></button>`;
    modal('打开牌局',`<div class="files">${docs.map(row).join('')}</div><div class="actions"><button id="upload">${icon('upload')} 导入教学 JSON</button></div>`);
    dialog.querySelectorAll('[data-doc]').forEach(b=>b.onclick=()=>attempt(()=>openScene(docs[b.dataset.doc])));
    $('#upload').onclick=()=>$('#jsonFile').click();
  }catch(e){error(e)}
};
async function readFile(el) {
  const file=el.files[0];el.value='';
  if(file.size>1024*1024)throw Error('文件不能超过 1 MB');
  if(el.id==='ydkFile'&&!file.name.toLowerCase().endsWith('.ydk'))throw Error('请选择 .ydk 文件');
  try{return [file.name,new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())];}
  catch{throw Error('文件读取失败，请确认文件为 UTF-8。');}
}
$('#jsonFile').onchange=async e=>{
  try{
    const [name,txt]=await readFile(e.target), doc=JSON.parse(txt);
    openScene({name:name.replace(/\.json$/i,'').slice(0,60),scene:doc.scene??doc});
  }catch(e){error(e)}
};
$('#ydkFile').onchange=async e=>{
  try{
    const [name,txt]=await readFile(e.target),s=ydkSide;
    const piles=parseYdk(txt,cards);
    modal('导入 '+seat(s)+' 方牌组',`<p>${esc(name)} · 主卡组 ${piles.deck.length} 张，额外 ${piles.extra.length} 张</p>
    <p>仅替换该方主卡组和额外卡组。场上、手牌、墓地与除外区不变，不自动扣减同名卡。若要还原整副牌，请先新建空白牌局，再从牌组移动卡片。</p>
    <div class="actions"><button class="primary" id="confirmDeck">替换两组牌</button></div>`);
    $('#confirmDeck').onclick=()=>attempt(()=>{
      apply({...scene,[s]:{...scene[s],...piles}},null);side=s;dialog.close();pickPile(s,'deck');
    });
  }catch(e){error(e)}
};
$('#save').onclick=()=>{
  modal('保存牌局',`<div class="form">${nameField()}</div><p>本机保存会新增一个版本。导出的教学 JSON 可由 lesson.py 直接打开，包含双方手牌与牌序。</p>
    <div class="actions"><button id="download">${icon('download')}导出 JSON</button><button class="primary" id="write">保存到本机</button></div>`);
  $('#download').onclick=()=>{
    const a=document.createElement('a');
    a.download=($('#name').value.trim()||title).replace(/[\\/:*?"<>|]/g,'-')+'.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify(scene,null,2)],{type:'application/json'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    dialog.close();
  };
  $('#write').onclick=async e=>{
    const b=e.currentTarget;b.disabled=true;
    try{
      const name=$('#name').value.trim();
      await api('save',{name,scene});
      title=name;render();dialog.close();notify('已保存，可在「打开」中找回');
    }catch(e){error(e)}finally{b.disabled=false}
  };
};
$('#help').onclick=()=>{
  modal('操作说明',`<div class="guide">
  <h3>快速摆场</h3><p>按 / 搜卡。在卡库选好席位和区域，点「连续添加」，再逐张点卡图，按 Esc 结束。按住 Shift 点多个空位可以连放同一张卡。点击场上卡片的攻守或表里标记，可直接切换表示形式。</p>
  <p>手牌要从现有卡组取出时，点牌桌上的「卡组」，按名称或卡号筛选，点「拿到手牌」或「置顶」。从卡库添加会额外增加卡片。</p>
  <h3>查牌与摆场</h3><p>点选卡片库中的卡，再点场上空格。也可以从卡库直接拖到目标手牌或卡区。中间的两个额外怪兽区由双方共享，放置前在右侧选择席位。</p>
  <h3>换区与整理</h3><p>选中已放置的卡，再点空格会移动它。右侧可改攻守、表里、正规出场标记，或复制、删除。点牌堆可查看、排序和取牌。牌顶显示在最上方。</p>
  <p>删除后可在右栏或牌堆内点「撤销删除」，卡片会回到原位。要保留这张卡并移到除外区，请选「除外区」。</p>
  <h3>在 MDPro3 中开始</h3><p>点 LP 改生命值。右上角的开始按钮会校验摆场并打开原生残局。双方在同一个游戏窗口操作，规则与连锁由客户端处理。要跨回合，请给双方主卡组留牌。</p>
  <p>每次启动使用点击时的场面。要重开，请先退出本次 MDPro3，再回工坊调整。工坊生成的残局保存在客户端 Puzzle 目录，含双方手牌和牌序。</p>
  <p>点右侧卡图放大卡文。Ctrl+S 保存 · Ctrl+Z 撤销 · Ctrl+Y 重做 · Delete 删除 · Esc 取消选择</p></div>
  <div class="actions"><button id="exit">关闭本地工坊</button></div>`);
  $('#exit').onclick=async()=>{
    if(!confirm('将同时关闭管理中心和所有工坊页面的服务。请先保存各标签页的编辑，确定关闭？'))return;
    try{
      await api('exit');
      dialog.close();
      document.body.innerHTML='<div class="empty">本地工坊已关闭。可以关闭此标签页，需要时双击「教学工坊.cmd」重新启动。</div>';
    }catch(e){error(e)}
  };
};
async function copy(text) {
  try{await navigator.clipboard.writeText(text);notify('已复制')}catch{notify('请手动选中内容复制',true)}
}
$('#check').onclick=async e=>{
  const b=e.currentTarget, before=scene;
  b.disabled=true;
  try{
    const r=await api('check',{scene});
    notify(before===scene?'原生校验通过，共 '+r.verified_cards+' 张卡':'场面已改变，请重新校验');
  }catch(e){error(e)}finally{b.disabled=false}
};

let live, poll;
duel.oncancel=e=>e.preventDefault();
const stopButton='<button class="danger" id="finish">收题</button>';
function liveContent(content) {
  duel.innerHTML=content+'<div class="error" role="alert"></div>';
  if(!duel.open)duel.showModal();
  if($('#finish'))$('#finish').onclick=()=>{
    if(confirm('提前结束本次教学并保存回放？收题不判胜负。')) request('finish',{run:live.run});
  };
}
function liveBoard(v,owner) {
  const who=owner===v.player?'我':'敌', lp=v.lp[who==='我'?0:1];
  const cells=Object.entries(v.cards).filter(([loc])=>loc.startsWith(who)&&!loc.endsWith('数量'));
  return `<section class="live-player ${owner}"><div class="row"><b>${seat(owner)} 方</b><b>LP ${lp}</b></div>
    <small>卡组 ${v.cards[who+'D数量']}　手牌 ${v.cards[who+'H数量']}　额外 ${v.cards[who+'E数量']}</small>
    ${cells.map(([loc,label])=>`<div class="card-line"><small>${esc(loc.slice(1))}</small>${esc(label)}</div>`).join('')}</section>`;
}
function question(v) {
  const options=v.choices||[], selected=[];
  const multi=v.ordering || v.sum || v.multiselect && v.max!==1 || v.place_count>1;
  const min=v.ordering?options.length:v.place_count??v.min??(v.sum?0:1);
  const max=v.ordering?options.length:v.place_count??v.max??(v.sum?options.length:1);
  const cancel=i=>v.kind===15 && /^\[\d+\] 取消$/.test(options[i]);
  liveContent(`<div class="modal-head"><h2>教师演示 · 第 ${v.turn} 回合</h2><span>${esc(v.phase)}　${v.active==='我'?seat(v.player):v.player==='a'?'B':'A'} 方行动</span>${stopButton}</div>
    <div class="live-body"><div class="overview">${liveBoard(v,'b')}${liveBoard(v,'a')}</div>
    <section class="question">
    <h2>${seat(v.player)} 方选择 · ${esc(v.prompt)}</h2>
    ${v.chain?.length?`<p class="chain">连锁　${v.chain.map(esc).join(' → ')}</p>`:''}
    ${v.targets?.length?`<p>目标　${esc(v.targets.join('、'))}</p>`:''}
    <p>${esc(v.hint)} ${esc(v.note)}</p>
    ${v.already?.length?`<p>已选　${esc(v.already.join('、'))}</p>`:''}
    ${v.sum?`<p>素材要求　${esc(JSON.stringify({...v.sum,choices:undefined}))}</p>`:''}
    <div class="answers">${options.map((c,i)=>`<button data-choice="${i}">${esc(c)}<b></b></button>`).join('') ||
      '<p>此特殊询问需要外部控制端处理，工坊不会代答。可收题后调整场景。</p>'}</div>
    ${v.recent?.length?`<details><summary>最近变化</summary><p>${v.recent.map(esc).join('<br>')}</p></details>`:''}
    <div class="actions"><small id="selection"></small><button class="primary" id="submit" disabled>确认选择</button></div>
    </section></div>`);
  const buttons=[...duel.querySelectorAll('[data-choice]')];
  const draw=()=>{
    buttons.forEach((b,i)=>{
      b.classList.toggle('on',selected.includes(i));
      b.querySelector('b').textContent=selected.includes(i)?selected.indexOf(i)+1:'';
    });
    $('#selection').textContent=multi?`已选 ${selected.length} · 需 ${min}${min===max?'':'–'+max} 项`:'仅提交当前窗口';
    $('#submit').disabled=!options.length || !(multi?cancel(selected[0]) || selected.length>=min&&selected.length<=max:selected.length===1);
  };
  buttons.forEach((b,i)=>b.onclick=()=>{
    if(!multi || cancel(i) || cancel(selected[0])) selected.length=0;
    if(selected.includes(i))selected.splice(selected.indexOf(i),1);
    else if(!multi || selected.length<max)selected.push(i);
    draw();
  });
  draw();
  $('#submit').onclick=()=>{
    const pick=v.ordering?{order:selected}:multi&&!cancel(selected[0])?{indices:selected}:{choice:selected[0]};
    request('answer',{run:live.run,seat:v.player,payload:{id:v.id,reason:'教师手动选择',...pick}});
  };
}
function showStatus(s) {
  live=s;
  if(s.phase==='playing') {
    if (s.mode==='exam'){
      const commands=['a','b'].map(k=>`python -X utf8 drive.py "${s.path}" --seat ${k} --stream`);
      if(!$('#exam')){
        liveContent(`<div class="modal-head"><h2 id="exam">分席练习进行中</h2>${stopButton}</div>
        <p>请两位选手在 headless 目录分别执行本席命令，保持进程运行并逐题作答。不要把编辑器或全信息存档分享给选手。</p>
        ${commands.map((cmd,i)=>`<h3>${i?'B':'A'} 方</h3><div class="row"><code>${esc(cmd)}</code><button data-cmd="${i}" class="icon" title="复制命令">${icon('copy')}</button></div>`).join('')}`);
        duel.querySelectorAll('[data-cmd]').forEach(el=>el.onclick=()=>copy(commands[el.dataset.cmd]));
      }
      poll=setTimeout(()=>request('status'),1500);
    }else if(s.view)question(s.view);
    else{
      liveContent(`<div class="modal-head"><h2>等待原生引擎</h2>${stopButton}</div>`);
      poll=setTimeout(()=>request('status'),500);
    }
  }else if(s.phase==='idle'){
    duel.close();return;
  }else{
    const r=s.result, done=s.phase==='finished', winner=r?.winner;
    const outcome=!done?'对局已停止':!winner?'已收题 · 未判胜负':winner==='draw'?'平局':seat(winner)+' 方获胜';
    liveContent(`<h2>${outcome}</h2>${r?`<p>第 ${r.turn} 回合　A 方 LP ${r.lp.a}　B 方 LP ${r.lp.b}</p>`:''}
      <p>${done?'已保存全信息回放':'本次运行目录'}</p><code>${esc(s.path)}${done?'/teacher/lesson.yrp3d':''}</code>
      <p id="imported"></p><div class="actions"><button id="edit">返回编辑</button>${done?'<button id="replay">导入 MDPro3</button>':''}<button class="primary" id="again">再来一局</button></div>`);
    $('#edit').onclick=()=>duel.close();
    $('#again').onclick=()=>request('start',{scene});
    if($('#replay'))$('#replay').onclick=async e=>{
      const b=e.currentTarget;b.disabled=true;
      try{const r=await api('replay',{run:s.run});$('#imported').textContent='已导入，请在「观看回放」中打开 '+r.imported}
      catch(e){b.disabled=false;error(e)}
    };
  }
  if(s.error)error(Error(s.error));
}
async function request(action,data) {
  clearTimeout(poll);
  if(action!=='status')liveContent('<h2>正在连接原生引擎…</h2>');
  try{showStatus(await api(action,data))}
  catch(e){
    liveContent('<h2>未能继续</h2><div class="actions"><button id="return">返回编辑</button><button class="primary" id="refresh">重新读取状态</button></div>');
    $('#refresh').onclick=()=>request('status');
    $('#return').onclick=()=>duel.close();
    error(e);
  }
}
$('#start').onclick=async e=>{
  const b=e.currentTarget, label=b.innerHTML;
  b.disabled=true;
  b.textContent='正在校验并启动…';
  try{
    const result=await api('client',{scene});
    notify('已启动 MDPro3，请在游戏窗口继续操作');
    $('#status').textContent='已启动 MDPro3';
    $('#status').title='最近启动的残局  '+result.puzzle;
  }catch(e){error(e)}finally{b.innerHTML=label;b.disabled=false}
};
$('#practice').onclick=()=>{
  modal('无窗口练习',`<p>此入口使用独立教学进程。教师演示在网页中手动操作双方，分席练习需要两位外部控制者。收题后可导入回放。</p>
    <div class="form"><label>练习模式<select id="style"><option value="demo">教师演示</option><option value="exam">分席练习</option></select></label>
    <label>随机种子<input id="seed" type="number" min="1" value="${scene.seed}"></label></div>
    <div class="actions"><button class="primary" id="beginPractice">开始练习</button></div>`);
  $('#style').value=scene.mode;
  $('#beginPractice').onclick=()=>attempt(()=>{
    const mode=$('#style').value, seed=Number($('#seed').value);
    if(mode!==scene.mode||seed!==scene.seed)apply({...scene,mode,seed});
    dialog.close();
    request('start',{scene});
  });
};
async function boot() {
  $('main').inert=$('header').inert=$('footer').inert=true;
  const data=await api('catalog');
  const lookup=new Map(data.cards.map(c=>[c.id,c]));
  for(const n of favorites)if(lookup.has(n))cards.set(n,lookup.get(n));
  for(const c of lookup.values())cards.set(c.id,c);
  if(favorites.every(n=>cards.has(n)))examples['青眼与黑魔术师']=classic;
  Object.assign(examples,data.examples);
  title=Object.keys(examples)[0];scene=normalize(examples[title],cards);
  if(entry==='blank'){
    title='未命名牌局';scene=normalize({a:{},b:{},mode:'demo'},cards);
  }else if(entry && Object.hasOwn(examples,entry)){
    title=entry;scene=normalize(examples[title],cards);
  }else if(entry){
    const doc=await api('load-scene',{id:entry});
    title=doc.name;scene=normalize(doc.scene,cards);
  }else if(sessionStorage.scene){
    try{
      const cache=JSON.parse(sessionStorage.scene);
      scene=normalize(cache.scene,cards);title=cache.title;side=cache.side;
    }catch{notify('未能恢复临时编辑，已打开示例',true)}
  }
  chosen={card:cards.keys().next().value};
  search();render();
  $('#status').textContent='A 方先手 · 主要阶段 1';
  $('main').inert=$('header').inert=$('footer').inert=false;
  const s=await api('status');
  if(s.phase==='playing')showStatus(s);
}
boot().catch(e=>{$('#status').textContent='连接失败';modal('未能打开工坊','<p>'+esc(e.message)+'</p>')});
