import { parseSections } from './ydk.mjs';

const phases={waiting:'等待接入',starting:'正在发牌',playing:'对战中',finished:'对战结束',stopped:'已中止'};
const order=['A','B'];
const stops={cancelled:'已取消等待，没有发牌。',ready_timeout:'10 分钟内双方未全部准备，等待已结束。',
  timeout:'本局等待超时，未自动作答或判胜。',rejected:'原生引擎拒绝了房间或牌表，请检查两副牌的卡片数量与可用范围。'};
const zones={M:'怪兽',S:'魔陷',G:'墓地',B:'除外'};
function fresh(){
  const t=new Date(), pad=n=>String(n).padStart(2,'0');
  return {name:'练习赛-'+[t.getMonth()+1,t.getDate(),t.getHours(),t.getMinutes(),t.getSeconds()].map(pad).join(''),
    players:['gpt','deepseek'],first:0,files:[null,null],confirmed:false};
}

export function createLobby({api,esc,icon}){
  let root, state, draft=fresh(), busy=false, loading=false, last='', revision=0;
  const find=s=>root.querySelector(s);
  const alert=text=>{find('#lobby-error').textContent=text;};
  const say=text=>{find('#lobby-info').textContent=text;};
  const pairs=()=>Object.entries(state.players);
  function seat(i){
    const options=pairs().map(([id,name])=>`<option value="${id}" ${draft.players[i]===id?'selected':''}>${esc(name)}</option>`).join('');
    return `<section class="duelist">
      <div class="seat-title"><h3>${order[i]} 席</h3><label class="first"><input name="first" type="radio" value="${i}" ${draft.first===i?'checked':''}>先攻</label></div>
      <select aria-label="${order[i]} 席模型" data-player="${i}">${options}</select>
      <input type="file" accept=".ydk" id="file-${i}" hidden>
      <button type="button" data-file="${i}" class="drop">${icon('decks')}<span></span></button>
      <div class="report" aria-live="polite"></div>
    </section>`;
  }
  function editor(){
    return `<form id="create">
      <div class="room-name"><label for="room-name">房间名</label><input id="room-name" maxlength="60" value="${esc(draft.name)}" required>
      <span>单局　·　8000 LP　·　无禁限　·　自动洗牌</span></div>
      <div class="matchup">${seat(0)}${seat(1)}</div>
      <div class="confirm">${state.network==='stock'?
        '<label class="risk"><input type="checkbox" id="protected">原版服务可能监听所有网卡。我已确认使用可信网络，并限制了外部入站。</label>':
        '<span class="local">仅本机监听</span>'}
        <button class="primary" type="submit">创建房间</button></div>
      <p id="hint"></p></form>`;
  }
  function sync(){
    const form=find('#create');
    if(!form)return;
    let bad=0;
    for(const [i,node] of [...form.querySelectorAll('.duelist')].entries()){
      const f=draft.files[i],report=node.querySelector('.report'),drop=node.querySelector('.drop');
      node.querySelector('select').value=draft.players[i];
      drop.querySelector('span').textContent=f?.name||'选择或拖入 YDK 牌表';
      drop.setAttribute('aria-label',order[i]+' 席 '+(f?'更换牌表 '+f.name:'选择牌表'));
      report.classList.toggle('problem',!!f?.error);
      report.textContent=f?.error||f?.summary||(f?'正在核对牌表…':'可从 MDPro3 的 Deck 目录选择');
      if(f?.warning){
        const msg=document.createElement('p');msg.className='problem';msg.textContent=f.warning;report.append(msg);
      }
      if(!f?.summary)bad++;
    }
    const reason=!draft.name.trim()?'请填写房间名':bad?'请为双方选择通过检查的牌表':
      state.network==='stock'&&!draft.confirmed?'请先确认网络条件':'创建后还需邀请两个独立对话，各自确认准备才会发牌。';
    find('#hint').textContent=busy?'正在核对资源并创建房间…':reason;
    for(const el of form.elements)el.disabled=busy;
    find('[type=submit]').disabled=busy||!!bad||!draft.name.trim()||(state.network==='stock'&&!draft.confirmed);
  }
  async function select(i,file){
    if(!file||busy)return;
    const f={name:file.name};
    draft.files[i]=f;
    sync();
    try{
      if(!file.name.toLowerCase().endsWith('.ydk')||file.size>1024*1024)throw Error('请选择 1 MB 以内的 .ydk 文件。');
      const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      const {counts,issues,duplicates}=await api('check-deck',{text});
      if(issues.length)throw Error(issues.slice(0,3).join('。'));
      const parsed=parseSections(text);
      f.text=['#main',...parsed.deck,'#extra',...parsed.extra,'!side',...parsed.side].join('\n');
      f.summary=`主卡组 ${counts.deck} · 额外 ${counts.extra} · 副卡组 ${counts.side}　检查通过`;
      if(duplicates.some(d=>d.count>3))f.warning='同名卡超过 3 张，原生引擎可能拒绝此牌组。';
    }catch(e){f.error=e instanceof TypeError?'请检查连接和 UTF-8 文件编码。':e.message;}
    sync();
  }
  function bind(){
    const form=find('#create');
    if(!form)return;
    find('#room-name').oninput=e=>{draft.name=e.target.value;sync();};
    if(find('#protected')){
      find('#protected').checked=draft.confirmed;
      find('#protected').onchange=e=>{draft.confirmed=e.target.checked;sync();};
    }
    form.onchange=e=>{
      const el=e.target;
      if(el.name==='first')draft.first=Number(el.value);
      if(el.dataset.player!==undefined){
        const i=Number(el.dataset.player);
        if(draft.players[1-i]===el.value)draft.players[1-i]=draft.players[i];
        draft.players[i]=el.value;
        sync();
      }
    };
    for(const i of [0,1]){
      const input=find('#file-'+i),button=find('[data-file="'+i+'"]');
      button.onclick=()=>input.click();
      input.onchange=()=>{select(i,input.files[0]);input.value='';};
      button.ondragover=e=>{e.preventDefault();button.classList.add('hover');};
      button.ondragleave=()=>button.classList.remove('hover');
      button.ondrop=e=>{e.preventDefault();button.classList.remove('hover');select(i,e.dataTransfer.files[0]);};
    }
    form.onsubmit=async e=>{
      e.preventDefault();
      if(busy||find('[type=submit]').disabled)return;
      busy=true;revision++;alert('');sync();
      try{
        const result=await api('create-room',{name:draft.name.trim(),players:draft.players,first:draft.players[draft.first],
          decks:draft.files.map(f=>f.text),deck_names:draft.files.map(f=>f.name),firewall:draft.confirmed});
        draft={...fresh(),players:draft.players,first:draft.first};say('房间 '+result.name+' 正在启动…');
        find('#host').textContent='正在等待房间进程…';last='';
      }catch(err){alert(err.message);}
      finally{busy=false;sync();await refresh();}
    };
    sync();
  }
  function renderRoom(r,own){
    const waiting=own&&r.phase==='waiting',done=r.phase==='finished';
    const subtitle=done?`${r.winner==='draw'?'平局':r.winner?esc(r.winner)+' 获胜':'已终局'}　·　${r.turn} 回合　·　${r.elapsed} 秒`:
      r.phase==='stopped'?(stops[r.stop]||'未判胜负。请检查环境诊断和本局 referee/error.json。'):
      waiting?'把下方两份提示分别发给对应的模型对话。10 分钟内双方准备后自动开局。':
      r.turn?'第 '+r.turn+' 回合　'+esc(r.stage):'等待双方控制端';
    return `<section class="panel match">
      <div class="room-top"><h2>${esc(r.name)}</h2><em>${phases[r.phase]}${r.fixture?' · 机械测试':''}</em></div><p>${subtitle}</p>
      <div class="matchup">${r.seats.map((s,i)=>`<section class="duelist">
        <div class="seat-title"><h3>${esc(s.name)} · ${s.first?'先攻':'后攻'}</h3><b>${s.lp===null?'':Math.max(0,s.lp)+' LP'}</b></div>
        ${r.phase==='waiting'?`<p>${s.ready?'已准备，等待对方':'尚未准备'}</p>`:''}
        ${waiting&&!s.ready?`<button class="primary" data-invite="${i}">复制 ${esc(s.name)} 接管提示</button>`:''}
        ${r.phase==='playing'&&s.active?'<em>当前回合</em>':''}
        ${Object.entries(s.cards).map(([slot,label])=>`<div class="zone"><small>${zones[slot[0]]} ${Number(slot.slice(1))+1}</small>${esc(label)}</div>`).join('')}
      </section>`).join('')}</div>
      ${r.chain.length?'<p class="chain">连锁　'+r.chain.map((c,i)=>'C'+(i+1)+' '+esc(c.player)+' · '+esc(c.card)).join(' → ')+'</p>':''}
      ${waiting?'<button type="button" data-cancel>取消等待</button>':''}
      ${done?'<div class="confirm"><span>双方回放已保存，含隐藏信息，请勿公开裁判日志。</span><button data-archive>打开回放目录</button></div>':''}
    </section>`;
  }
  function render(){
    const own=state.rooms.find(r=>r.name===state.name&&state.status);
    const canEdit=!state.running&&!state.error;
    const head=own?renderRoom(own,true):state.status==='failed'?'<p class="problem">房间未能启动，请核对环境和房间名。</p>':
      state.running?'<p>正在启动房间…</p>':'';
    const html=head+(state.running?'':state.error?`<p class="problem">${esc(state.error)}</p>`:
      `<div class="intro"><h2>${state.name?'再开一局':'创建对战'}</h2><p>需要两位能在本机执行命令的 AI。大厅负责建房，你负责把邀请发到两个对话。</p></div>`);
    const key=html+state.network+canEdit;
    if(key!==last){
      last=key;
      find('#host').innerHTML=html+(canEdit?editor():'');
      bind();
      say('');
      find('#copy').hidden=true;
    }
    const others=state.rooms.filter(r=>r!==own);
    const otherHtml=others.length?'<h2>其他活动房间 · 仅观战</h2>'+others.map(r=>renderRoom(r,false)).join(''):'';
    if(find('#others').innerHTML!==otherHtml)find('#others').innerHTML=otherHtml;
  }
  async function refresh(){
    if(!root?.isConnected||loading||busy)return;
    const id=revision;
    loading=true;
    try{
      const value=await api('lobby');
      if(id!==revision||busy)return;
      state=value;render();
      find('#offline').textContent='';
    }catch(e){if(id===revision)find('#offline').textContent='刷新失败，当前信息可能过期。'+e.message;}
    finally{loading=false;}
  }
  async function mount(node){
    root=node;last='';revision++;loading=false;
    root.innerHTML='<p role="alert" id="offline"></p><div id="host">正在读取大厅…</div><p id="lobby-error" role="alert"></p><p role="status" id="lobby-info"></p><textarea aria-label="手动复制提示" id="copy" readonly hidden></textarea><div id="others"></div><p class="note">仅展示公开场面，每 2.5 秒更新。不要把管理中心网址发给选手。大厅不会自动接入模型或替任何一方答题。</p>';
    root.onclick=async e=>{
      const b=e.target.closest('button');
      if(!b||busy)return;
      const name=state.name;
      alert('');
      try{
        if(b.hasAttribute('data-archive'))await api('room-replays',{name});
        if(b.hasAttribute('data-cancel')&&confirm('取消等待中的房间？已经开始发牌的对战将继续。')){
          await api('cancel-room',{name});say('已申请取消，正在核对房间状态…');await refresh();
        }
        if(b.dataset.invite!==undefined){
          const r=state.rooms.find(r=>r.name===name);
          const who=r.seats[Number(b.dataset.invite)].name;
          const {text}=await api('invite',{name,seat:who.toLowerCase()});
          if(!b.isConnected)return;
          try{await navigator.clipboard.writeText(text);say('已复制 '+who+' 的接管提示，请发给对应对话。');find('#copy').hidden=true;}
          catch{const box=find('#copy');box.value=text;box.hidden=false;box.select();say('请手动复制下方提示给 '+who+'。');}
        }
      }catch(err){alert(err.message);}
    };
    await refresh();
  }
  return {mount,refresh};
}
