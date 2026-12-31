const $=id=>document.getElementById(id),paths={
copy:'M9 9h11v12H9zM15 6V3H4v12h2',sun:'M4 18a8 8 0 0116 0M2 18h20M6 22h12M12 2v4M2 7l3 3M22 7l-3 3',
plus:'M12 4v16M4 12h16',pin:'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1116 0M15 10a3 3 0 11-6 0 3 3 0 116 0',down:'M7 10l5 5 5-5',globe:'M22 12a10 10 0 11-20 0 10 10 0 1120 0M2 12h20M12 2q-9 10 0 20 9-10 0-20',arrow:'M12 20V4M5 11l7-7 7 7',refresh:'M21 4v6h-6M3 20v-6h6M21 10a9 9 0 00-16-4M3 14a9 9 0 0016 4',shield:'M12 2l9 4v6q0 6-9 10-9-4-9-10V6zM8 12l3 3 5-6',next:'M5 12h14M14 7l5 5-5 5',file:'M6 3h12v18H6zM9 8h6M9 12h6M9 16h4',map:'M2 5l7-2 6 3 7-2v15l-7 2-6-3-7 2zM9 3v15M15 6v15'}
document.querySelectorAll('i').forEach(i=>icon(i,i.dataset.icon))
function icon(i,k){i.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>'}
function node(parent,tag,text,cls){const n=document.createElement(tag);n.textContent=text||'';if(cls)n.className=cls;parent.append(n);return n}
const groups=[
  [['资格判断','我退休了，现在能办销户提取吗？'],['规则与结息','退休和离职提取有什么区别？能取多少、销户怎么结息，和养老金有什么关系？'],['办理指南','退休提取线上、线下和跨省通办怎么选？需要哪些材料、多久办好？']],
  [['代办风险','有人收费代取，说能包过，可信吗？我怎么自己办？'],['家属代办','子女可以代办退休提取吗？要带哪些材料？'],['异地转移','我现在在外地工作并缴存，原来的公积金需要转移吗？']],
  [['贷款限制','公积金贷款没还清能退休提取吗？'],['冻结与封存','账户显示封存，又被法院冻结了，现在能办退休提取吗？'],['单位注销','原单位已经注销，公积金封存多年，退休后如何办理？']]
]
history.scrollRestoration='manual'
let batch=0,city='',session=crypto.randomUUID(),busy=false,clearCity=false
let active,docs=[],region='',lastReply
const input=$('question'),dialog=$('dialog')
function hint(text=''){$('hint').hidden=!text;$('hint').textContent=text}
function button(el,txt,fn){const b=node(el,'button',txt);b.type='button';b.onclick=fn;return b}
function cards(){
  $('cards').replaceChildren()
  groups[batch].forEach(([name,q],i)=>{
    const b=button($('cards'),'',()=>send(q)),t=node(b,'b')
    icon(node(t,'i'),['shield','file','map'][i])
    node(t,'span',name);b.title=q
  })
}
cards()
$('rotate').onclick=()=>{batch=(batch+1)%groups.length;cards()}
function setCity(c){city=c;$('city').textContent=c||'缴存地'}
function choose(title,opts,action,custom=false){
  $('dialogTitle').textContent=title
  const panel=$('options')
  panel.replaceChildren()
  function apply(k){dialog.close();action(k)}
  for(const [k,v,desc] of opts){
    const b=button(panel,v,()=>apply(k))
    if(desc)node(b,'small',desc)
  }
  if(custom){
    const f=node(panel,'form'),field=node(f,'input')
    field.placeholder='其他缴存城市，如成都'
    field.setAttribute('aria-label','其他缴存城市')
    field.required=true;field.pattern='[一-龥]{2,12}'
    node(f,'button','确认城市')
    f.onsubmit=e=>{e.preventDefault();apply(field.value)}
  }
  dialog.showModal()
}
$('place').onclick=()=>choose('选择公积金缴存地',[['北京','北京'],['广州','广州'],['','暂不选择','也可以直接在对话里说明']],c=>{
  if(city!==c){
    clearCity=true
    setCity(c);
    if(lastReply){lastReply.querySelector('.options')?.remove();hint('下次发送将从新的缴存地开始对话。')}
  }
},true)
$('close').onclick=()=>dialog.close()
function zoom(val){
  $('zoom').setAttribute('aria-pressed',val)
  document.documentElement.classList.toggle('large',val)
  localStorage.setItem('large',String(val))
}
zoom(localStorage.getItem('large')==='true')
$('zoom').onclick=()=>zoom(!$('zoom').matches('[aria-pressed=true]'))
function view(library=false){
  const talk=$('chat').childElementCount>0
  document.querySelector('main').classList.toggle('talk',talk&&!library)
  $('docs').hidden=!library;$('ask').hidden=library
  $('welcome').hidden=$('popular').hidden=talk||library
  $('chat').hidden=!talk||library
  $('home').classList.toggle('on',!library);$('library').classList.toggle('on',library)
}
function ready(value){
  busy=!value
  $('place').disabled=busy
  $('send').disabled=busy||!input.value.trim()
  $('ask').setAttribute('aria-busy',busy)
  for(const b of document.querySelectorAll('.options button'))b.disabled=busy
}
$('home').onclick=()=>{view();bottom()}
$('new').onclick=()=>{
  active?.abort()
  session=crypto.randomUUID()
  $('chat').replaceChildren();input.value='';resizeInput();setCity('');clearCity=false;lastReply=null
  hint();ready(true);view();window.scrollTo(0,0);input.focus({preventScroll:true})
}
function link(n,s){
  const url=new URL(s.url)
  if(url.protocol!=='https:'||!url.hostname.endsWith('.gov.cn'))return
  const a=node(n,'a',s.title+' ↗');a.href=url.href;a.target='_blank';a.rel='noopener noreferrer'
}
function renderDocs(limit=12){
  const term=$('filter').value.trim(),el=$('sources')
  el.replaceChildren()
  const matches=docs.filter(s=>(!region||s.city===region)&&[s.city,s.city+'市',s.title,...s.items].some(x=>x.includes(term)))
  $('docCount').textContent='共 '+matches.length+' 份资料'
  for(const s of matches.slice(0,limit)){
    const a=node(el,'article')
    node(a,'strong',s.city+' · '+s.published+'  ')
    link(a,s)
    for(const item of s.items){
      const p=node(a,'p')
      if(!term||!item.includes(term)){p.textContent=item;continue}
      item.split(term).forEach((v,i)=>{if(i)node(p,'mark',term);p.append(v)})
    }
  }
  if(matches.length>limit)button(el,"加载更多",()=>renderDocs(limit+12))
  if(!el.childElementCount){
    node(el,'p','没有匹配的政策，请尝试其他关键词。')
    button(el,'清除筛选',()=>{$('filter').value='';filterRegion('')})
  }
}
function filterRegion(value){
  region=value
  const row=$('regions');row.replaceChildren()
  const select=node(row,'select')
  select.setAttribute('aria-label','按地区筛选')
  const areas=[...new Set(docs.map(s=>s.city))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
  for(const name of ['',...areas])node(select,'option',name||'全部地区').value=name
  select.value=region
  select.onchange=()=>{region=select.value;renderDocs()}
  node(row,'span').id='docCount'
  renderDocs()
}
$('filter').oninput=()=>renderDocs()
$('library').onclick=async()=>{
  view(true);window.scrollTo(0,0)
  const el=$('sources');el.textContent='正在读取…'
  try{
    const res=await fetch('/policies')
    if(!res.ok)throw Error()
    docs=await res.json();filterRegion(region)
  }catch{el.textContent='政策库暂时无法读取，请稍后重试。';button(el,'重试',$('library').onclick)}
}
function bottom(){
  const chat=$('chat')
  chat.scrollTop=chat.scrollHeight
}
function resizeInput(){
  input.style.height='auto'
  input.style.height=input.scrollHeight+'px'
}
function formatText(prose,text){
  prose.replaceChildren()
  for(const part of text.split(/(\*\*[^*\n]+\*\*)/g)){
    if(part.startsWith('**')&&part.endsWith('**'))node(prose,'b',part.slice(2,-2))
    else prose.append(part)
  }
}
function documentKey(url){
  const u=new URL(url)
  u.hash=''
  for(const key of [...u.searchParams.keys()]){
    if(/^utm_|^isappinstalled$/i.test(key)||(key==='from'&&['message','timeline','singlemessage','groupmessage'].includes(u.searchParams.get(key))))u.searchParams.delete(key)
  }
  u.searchParams.sort()
  return u.href
}
function showSearch(el,steps,result=null){
  if(!steps?.length)return
  let panel=el.querySelector('.searchTrace')
  if(!panel){
    panel=node(el,'details','','searchTrace')
    el.prepend(panel)
    panel.open=!result
  }
  const running=steps.filter(s=>s.status==='running')
  const failed=s=>!['running','ok','not_found','no_evidence'].includes(s.status)
  const unique=rows=>new Set(rows.flatMap(s=>s.links).map(documentKey)).size
  const total=unique(steps)
  const groups=[['local','本地'],['web','联网']].map(([key,name])=>{
    const list=steps.filter(s=>s.tool===key && s.status!=='running')
    return list.length ? name+' '+unique(list)+' 条' : ''
  }).filter(Boolean)
  const title=s=>s.tool==='local'?'正在查询本地知识库':'正在联网搜索'
  const active=[...new Set(running.map(title))].join('、')
  const errors=steps.filter(failed).length
  const summary=active || (errors===steps.length&&!total?'检索未成功':'已检索到 '+total+' 条资料')
  panel.replaceChildren()
  const head=node(panel,'summary')
  icon(node(head,'i','',active?'spinning':''),active?'refresh':'globe')
  node(head,'span',summary)
  if(groups.length)node(head,'span',groups.join(' · '),'counts')
  icon(node(head,'i','','chevron'),'down')
  const timeline=node(panel,'div','','timeline')
  for(const s of steps){
    const busy=s.status==='running',web=s.tool==='web'
    const row=node(timeline,'div','',busy?'running':failed(s)?'failed':'done')
    const label=busy?title(s):web?'联网搜索':'本地知识库'
    icon(node(row,'i'),web?'globe':'file')
    const info=node(row,'div')
    node(info,'span',label)
    const query=[s.city,s.query].filter(Boolean).join(' · ')
    if(query)node(info,'small',query)
    let count=busy?'检索中':s.count?'找到 '+s.count+' 条':'未找到资料'
    if(failed(s))count=(s.count?'返回 '+s.count+' 条，':'')+({timeout:'查询超时',unreachable:'网络不可用',interrupted:'已中断'}[s.status]||'查询失败')
    node(row,'span',count,'outcome')
    if(result){
      const docs=web?result.candidates:result.sources
      for(const doc of docs)if(s.links.includes(doc.url))link(info,doc)
    }
  }
  if(total<steps.reduce((sum,s)=>sum+s.links.length,0))node(timeline,'small','总数已合并重复链接，各次查询分别计数。')
}
function draw(el,a){
  el.replaceChildren()
  showSearch(el,a.steps,a)
  const prose=node(el,'div','','prose')
  formatText(prose,a.answer)
  if(a.note)node(el,'small',a.note)
  for(const [label,items] of [['本轮查阅的本地资料',a.sources],['联网候选 · 待核实',a.candidates]]){
    if(!items.length)continue
    const block=node(el,'details')
    node(block,'summary',label+'（'+items.length+'）')
    for(const s of items){
      link(block,s)
      if(s.published)node(block,'small','发布日期 '+s.published)
      if(s.excerpt)node(block,'p',s.excerpt)
    }
  }
  const copy=button(el,'',async()=>{
    try{await navigator.clipboard.writeText(prose.textContent);copy.textContent='已复制'}
    catch{copy.textContent='请选中文本复制'}
    setTimeout(()=>{copy.replaceChildren();icon(node(copy,'i'),'copy')},1800)
  })
  copy.className='copy';copy.title='复制回答';copy.setAttribute('aria-label',copy.title)
  icon(node(copy,'i'),'copy')
}
async function readAnswer(res,el){
  const reader=res.body.pipeThrough(new TextDecoderStream()).getReader()
  const steps=new Map()
  let buffer='',prose,answer=''
  try{
    while(true){
      const {value,done}=await reader.read()
      if(done)throw Error()
      const lines=(buffer+value).split('\n')
      buffer=lines.pop()
      for(const line of lines){
        if(!line.trim())continue
        const event=JSON.parse(line)
        if(event.error){const error=new Error();error.notice=event.error;throw error}
        if(event.result)return event.result
        if(event.progress){
          const chat=$('chat'),follow=chat.scrollHeight-chat.scrollTop-chat.clientHeight<60
          steps.set(event.progress.id,event.progress)
          const rows=[...steps.values()]
          showSearch(el,rows)
          const loading=el.querySelector('.loading')||node(el,'span','','loading')
          loading.hidden=rows.some(s=>s.status==='running')
          loading.textContent='正在整理回答'
          if(follow)bottom()
        }
        if(event.delta){
          const chat=$('chat'),follow=chat.scrollHeight-chat.scrollTop-chat.clientHeight<60
          el.querySelector('.loading')?.remove()
          if(!prose)prose=node(el,'div','','prose')
          answer+=event.delta;formatText(prose,answer)
          if(follow)bottom()
        }
      }
    }
  }catch(error){
    el.querySelector('.loading')?.remove()
    showSearch(el,[...steps.values()].map(s=>s.status==='running'?{...s,status:'interrupted'}:s))
    throw error
  }finally{reader.releaseLock()}
}
async function send(text,retry=null){
  if(busy||!text.trim())return
  if(/(?:\d[ -]?){7}|(?:验证码|密码)\s*[是:：]?\s*\d{4,6}/.test(text)){hint('请先删除证件号码、电话及账号等个人信息。');input.focus();return}
  const payload=retry?.payload||{session,city,mode:"auto",text,request_id:crypto.randomUUID(),reset_city:clearCity}
  hint();ready(false)
  if(!retry){
    if(input.value.trim()===text)input.value=''
    lastReply?.querySelector('.options')?.remove()
    node($('chat'),'div',text,'user')
  }
  const el=retry?.el||node($('chat'),'div','','reply')
  lastReply=el;el.replaceChildren()
  node(el,'span','正在回复','loading')
  view();resizeInput();bottom()
  if(matchMedia('(pointer:fine)').matches)input.focus({preventScroll:true})
  const controller=new AbortController()
  active=controller
  const timer=setTimeout(()=>controller.abort(),120000)
  try{
    const res=await fetch('/chat/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:controller.signal})
    if(!res.ok)throw Error()
    const a=await readAnswer(res,el)
    if(payload.session!==session)return
    const chat=$('chat'),follow=chat.scrollHeight-chat.scrollTop-chat.clientHeight<60
    clearCity=false;setCity(a.city);draw(el,a)
    if(follow)bottom()
  }catch(error){
    if(payload.session!==session)return
    if(el.querySelector('.prose'))node(el,'small','回复已中断，以上内容不完整。')
    else node(el,'small',error.notice||'本次请求未完成，请检查服务后重试。')
    button(node(el,'div','','options'),'重新发送',()=>send(text,{el,payload}))
  }finally{
    clearTimeout(timer)
    if(payload.session===session){
      ready(true)
      active=null
    }
  }
}
input.oninput=()=>{resizeInput();hint();$('send').disabled=busy||!input.value.trim()}
$('ask').onsubmit=e=>{e.preventDefault();send(input.value.trim())}
input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('ask').requestSubmit()}}
