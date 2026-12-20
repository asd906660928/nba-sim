const all=(s,root=document)=>Array.from(root.querySelectorAll(s))
const root=document.documentElement
try {root.dataset.theme=localStorage.theme||''}catch{}
document.querySelector('#mode').onclick=()=>{
 const dark=root.dataset.theme?root.dataset.theme==='dark':matchMedia('(prefers-color-scheme:dark)').matches
 root.dataset.theme=dark?'light':'dark'
 try{localStorage.theme=root.dataset.theme}catch{}
}
all('[data-match]').forEach(b=>b.onclick=()=>{
 all('[data-game]').forEach(g=>g.hidden=g.dataset.game!==b.dataset.match)
 all('[data-match]').forEach(a=>a.setAttribute('aria-pressed',a===b))
 b.scrollIntoView({inline:'nearest',block:'nearest'})
})
all('[data-view]').forEach(b=>b.onclick=()=>{
 const game=b.closest('article')
 all('[data-view]',game).forEach(a=>a.setAttribute('aria-pressed',a===b))
 all('[data-model]',game).forEach(m=>m.hidden=m.dataset.model!==b.dataset.view)
})
const search=document.querySelector('#search')
if(search)search.oninput=()=>all('tbody tr').forEach(row=>row.hidden=!row.innerText.toLowerCase().includes(search.value.toLowerCase().trim())&&!row.textContent.toLowerCase().includes(search.value.toLowerCase().trim()))
all('.sort th').forEach((th,i)=>th.querySelector('button').onclick=()=>{
 const table=th.closest('table'),body=table.tBodies[0]
 const dir=th.getAttribute('aria-sort')==='descending'?1:-1
 all('th',table).forEach(h=>h.removeAttribute('aria-sort'))
 th.setAttribute('aria-sort',dir>0?'ascending':'descending')
 const cmp=(a,b)=>{
 const x=a.cells[i].textContent,y=b.cells[i].textContent
 const nx=Number(x.replace('%','')),ny=Number(y.replace('%',''))
 return dir*(Number.isFinite(nx)&&Number.isFinite(ny)?nx-ny:x.localeCompare(y,'zh'))
 }
 body.append(...Array.from(body.rows).sort(cmp))
})
