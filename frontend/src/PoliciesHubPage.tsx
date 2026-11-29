import { useEffect, useMemo, useState } from 'react';
import { BookOpen, FileText, Printer, Search } from 'lucide-react';
import { request } from './api';
import { HelpLink } from './HelpSystem';

type PolicyMeta={slug:string;title_en:string;title_sw:string;summary_en:string;summary_sw:string;version:string;effective_from:string;requires_acceptance:boolean;applies_to:string;category:string;sort_order:number;change_note?:string|null;is_current?:boolean};
type PolicyDoc=PolicyMeta&{title:string;summary:string;body:string;language:'en'|'sw';reviewed:boolean};
const GROUPS:[string,string][]=[['basics','The basics'],['using','Using the app'],['data','Your data'],['special','Special groups'],['more','More']];
function markdownId(text:string){return text.toLowerCase().replace(/[^a-z0-9\s-]/g,'').trim().replace(/\s+/g,'-')}
function escapeHtml(text:string){return text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;')}
function policyHtml(markdown:string){
  const lines=markdown.split(/\r?\n/);const out:string[]=[];let paragraph:string[]=[];let list=false;let i=0;
  const flush=()=>{if(paragraph.length){out.push(`<p>${inline(paragraph.join(' '))}</p>`);paragraph=[]}};
  const closeList=()=>{if(list){out.push('</ul>');list=false}};
  while(i<lines.length){const line=lines[i].trim();
    if(!line){flush();closeList();i++;continue}
    if(line.startsWith('|')){flush();closeList();const rows:string[][]=[];while(i<lines.length&&lines[i].trim().startsWith('|')){const cells=lines[i].trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());if(!cells.every(x=>/^:?-{3,}:?$/.test(x)))rows.push(cells);i++}if(rows.length){const [head,...body]=rows;out.push('<div class="policy-table-wrap"><table><thead><tr>'+head.map(c=>`<th>${inline(c)}</th>`).join('')+'</tr></thead><tbody>'+body.map(row=>'<tr>'+head.map((_,ix)=>`<td>${inline(row[ix]??'')}</td>`).join('')+'</tr>').join('')+'</tbody></table></div>')}continue}
    const heading=line.match(/^(#{1,3})\s+(.+)$/);if(heading){flush();closeList();const level=heading[1].length;const text=heading[2].replace(/\*\*/g,'');const id=markdownId(text);out.push(`<h${level} id="${id}">${inline(text)}</h${level}>`);i++;continue}
    const item=line.match(/^[-*]\s+(.+)$/);if(item){flush();if(!list){out.push('<ul>');list=true}out.push(`<li>${inline(item[1])}</li>`);i++;continue}
    closeList();paragraph.push(line);i++
  }flush();closeList();return out.join('\n');
}
function inline(text:string){let safe=escapeHtml(text);safe=safe.replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/`([^`]+)`/g,'<code>$1</code>');safe=safe.replace(/(https:\/\/[^\s<]+)/g,'<a href="$1" target="_blank" rel="noreferrer">$1</a>');return safe}
function headings(markdown:string){return markdown.split(/\r?\n/).map(line=>line.match(/^#{2,3}\s+(.+)$/)).filter(Boolean).map(m=>({title:m![1].replace(/\*\*/g,''),id:markdownId(m![1].replace(/\*\*/g,''))}))}
function dateLabel(value:string,lang:'en'|'sw'){try{return new Intl.DateTimeFormat(lang==='sw'?'sw-KE':'en-GB',{day:'numeric',month:'short',year:'numeric'}).format(new Date(value))}catch{return value}}

export default function PoliciesHubPage({initialPath='/policies'}:{initialPath?:string}){
  const [items,setItems]=useState<PolicyMeta[]>([]);const [doc,setDoc]=useState<PolicyDoc|null>(null);const [versions,setVersions]=useState<PolicyMeta[]>([]);const [lang,setLang]=useState<'en'|'sw'>('en');const [search,setSearch]=useState('');const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [reviewed,setReviewed]=useState(false);const [path,setPath]=useState(initialPath);const [version,setVersion]=useState(new URLSearchParams(window.location.search).get('version')||'');
  const slug=path.split('/')[2]||'';
  useEffect(()=>{let alive=true;request<{reviewed:boolean;items:PolicyMeta[]}>('/policies').then(result=>{if(alive){setItems(result.items);setReviewed(result.reviewed)}}).catch(()=>{if(alive)setError('Policies could not be loaded. Please try again.')}).finally(()=>{if(alive)setLoading(false)});const pop=()=>{setPath(window.location.pathname);setVersion(new URLSearchParams(window.location.search).get('version')||'');};window.addEventListener('popstate',pop);return()=>{alive=false;window.removeEventListener('popstate',pop)}},[]);
  useEffect(()=>{if(!slug){setDoc(null);return}let alive=true;setError('');const query=new URLSearchParams({lang});if(version)query.set('version',version);Promise.all([request<PolicyDoc>(`/policies/${slug}?${query}`),request<PolicyMeta[]>(`/policies/${slug}/versions`)]).then(([detail,history])=>{if(alive){setDoc(detail);setVersions(history)}}).catch(()=>{if(alive){setDoc(null);setError('This policy page could not be found.')}});return()=>{alive=false}},[slug,lang,version]);
  function navigate(next:string){const url=next?`/policies/${next}`:'/policies';window.history.pushState({},'',url);setPath(url);setVersion('');window.scrollTo(0,0)}
  const visible=useMemo(()=>items.filter(item=>`${item.title_en} ${item.title_sw} ${item.summary_en} ${item.summary_sw}`.toLowerCase().includes(search.toLowerCase())),[items,search]);
  const currentIndex=items.findIndex(item=>item.slug===slug);const related=items.filter(item=>item.slug!==slug&&(item.category===doc?.category||item.requires_acceptance)).slice(0,3);const toc=doc?headings(doc.body):[];
  return <div className="policies-page"><header className="policies-topbar"><a href="/policies" className="policies-brand" onClick={e=>{e.preventDefault();navigate('')}}><BookOpen/> DocuMind <span>Policies</span></a><div><button className={lang==='en'?'active':''} onClick={()=>setLang('en')}>EN</button><button className={lang==='sw'?'active':''} onClick={()=>setLang('sw')}>SW</button><label className="policies-search"><Search size={16}/><input aria-label="Search policies" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search policies"/></label></div></header>
    <div className="policies-layout"><aside className="policies-sidebar"><h2>Policies</h2>{GROUPS.map(([category,title])=><section key={category}><h3>{title}</h3>{visible.filter(item=>item.category===category).map(item=><button key={item.slug} className={slug===item.slug?'selected':''} onClick={()=>navigate(item.slug)}>{lang==='en'?item.title_en:item.title_sw}</button>)}</section>)}</aside>
      <main className="policies-main">{loading&&<p role="status">Loading policies…</p>}{error&&<p className="policy-error" role="alert">{error}</p>}
        {!reviewed&&<div className="policy-draft-banner" role="status"><strong>DRAFT: not reviewed by a lawyer</strong><span>These pages are drafts. A Kenyan advocate must review them before they are treated as final.</span></div>}
        {!slug&&!loading&&<><div className="policy-heading"><div><h1>Policies Hub</h1><p>Read how DocuMind works, handles information, and supports different groups.</p></div><HelpLink helpId="policies.hub"/></div><div className="policy-card-grid">{GROUPS.map(([category,title])=><section key={category}><h2>{title}</h2>{visible.filter(item=>item.category===category).map(item=><button className="policy-card" key={item.slug} onClick={()=>navigate(item.slug)}><FileText/><span><strong>{lang==='en'?item.title_en:item.title_sw}</strong><small>{lang==='en'?item.summary_en:item.summary_sw}</small><time>Updated {dateLabel(item.effective_from,lang)}</time></span></button>)}</section>)}</div></>}
        {doc&&<><div className="policy-title-row"><div><h1>{doc.title}</h1><p>Version {doc.version} · {dateLabel(doc.effective_from,lang)}</p></div><button type="button" onClick={()=>window.print()}><Printer size={16}/> Print / Save as PDF</button></div><aside className="policy-in-short"><strong>{lang==='en'?'In short':'Kwa kifupi'}</strong><p>{doc.summary}</p></aside>{slug==='data-rights-deletion'?<HelpLink helpId="policies.data-rights"/>:<HelpLink helpId="policies.hub"/>}
          <details className="policy-mobile-toc"><summary>{lang==='en'?'On this page':'Yaliyomo'}</summary>{toc.map(item=><a key={item.id} href={`#${item.id}`}>{item.title}</a>)}</details>
          <div className="policy-reader-grid"><article className="policy-body" dangerouslySetInnerHTML={{__html:policyHtml(doc.body)}}/><nav className="policy-toc"><strong>{lang==='en'?'On this page':'Yaliyomo'}</strong>{toc.map(item=><a key={item.id} href={`#${item.id}`}>{item.title}</a>)}</nav></div>
          <section className="policy-versions"><h2>{lang==='en'?'Version history':'Historia ya matoleo'}</h2>{versions.map(item=><p key={item.version}><a href={`/policies/${slug}?version=${encodeURIComponent(item.version)}`} onClick={e=>{e.preventDefault();window.history.pushState({},'',`/policies/${slug}?version=${encodeURIComponent(item.version)}`);setVersion(item.version)}}>v{item.version}</a> · {dateLabel(item.effective_from,lang)} {item.is_current?'· Current':''} {item.change_note??''}</p>)}</section>
          {!!related.length&&<section className="policy-related"><h2>{lang==='en'?'Related policies':'Sera zinazohusiana'}</h2>{related.map(item=><button key={item.slug} onClick={()=>navigate(item.slug)}>{lang==='en'?item.title_en:item.title_sw}</button>)}</section>}
          <nav className="policy-previous-next"><button disabled={currentIndex<=0} onClick={()=>navigate(items[currentIndex-1]?.slug)}>{lang==='en'?'‹ Previous':'‹ Iliyotangulia'}</button><button disabled={currentIndex<0||currentIndex>=items.length-1} onClick={()=>navigate(items[currentIndex+1]?.slug)}>{lang==='en'?'Next ›':'Inayofuata ›'}</button></nav>
        </>}
      </main></div></div>
}
