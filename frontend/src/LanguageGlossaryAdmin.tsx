import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import { getErrorMessage, request } from "./api";
import { HelpLink } from "./HelpSystem";

type Term={id:string;en:string;sw:string;domain:string;notes:string|null};
export default function LanguageGlossaryAdmin({token}:{token:string}){
  const [items,setItems]=useState<Term[]>([]);const [en,setEn]=useState("");const [sw,setSw]=useState("");const [domain,setDomain]=useState("general");const [notes,setNotes]=useState("");const [error,setError]=useState("");const [busy,setBusy]=useState(false);
  async function refresh(){try{setItems(await request<Term[]>("/language/glossary",token))}catch(e){setError(getErrorMessage(e))}}
  useEffect(()=>{void refresh()},[token]);
  async function add(event:FormEvent){event.preventDefault();setBusy(true);setError("");try{const row=await request<Term>("/language/glossary",token,{method:"POST",body:JSON.stringify({en,sw,domain,notes:notes||null})});setItems(old=>[...old,row]);setEn("");setSw("");setNotes("")}catch(e){setError(getErrorMessage(e))}finally{setBusy(false)}}
  async function save(row:Term){try{const updated=await request<Term>(`/language/glossary/${row.id}`,token,{method:"PUT",body:JSON.stringify({en:row.en,sw:row.sw,domain:row.domain,notes:row.notes})});setItems(old=>old.map(item=>item.id===row.id?updated:item))}catch(e){setError(getErrorMessage(e))}}
  async function remove(row:Term){if(!window.confirm(`Delete ${row.en || row.domain} from the glossary?`))return;try{await request(`/language/glossary/${row.id}`,token,{method:"DELETE"});setItems(old=>old.filter(item=>item.id!==row.id))}catch(e){setError(getErrorMessage(e))}}
  return <section className="language-glossary-admin"><div className="help-section-heading"><h2>English and Kiswahili glossary</h2><HelpLink helpId="admin.language-glossary"/></div><p>Approved terms keep translations consistent for tax, legal, school, and business documents.</p>{error&&<p role="alert" className="admin-error">{error}</p>}
    <form className="language-glossary-form" onSubmit={add}><label>English term<input required value={en} onChange={e=>setEn(e.target.value)}/></label><label>Kiswahili term<input required value={sw} onChange={e=>setSw(e.target.value)}/></label><label>Domain<select value={domain} onChange={e=>setDomain(e.target.value)}>{["general","tax","legal","school","business"].map(value=><option key={value}>{value}</option>)}</select></label><label>Notes<input value={notes} onChange={e=>setNotes(e.target.value)}/></label><button className="admin-primary" disabled={busy}><Plus size={15}/> Add term</button></form>
    <div className="admin-list">{items.map(row=><article className="admin-row language-glossary-row" key={row.id}><label>English<input value={row.en} onChange={e=>setItems(old=>old.map(item=>item.id===row.id?{...item,en:e.target.value}:item))}/></label><label>Kiswahili<input value={row.sw} onChange={e=>setItems(old=>old.map(item=>item.id===row.id?{...item,sw:e.target.value}:item))}/></label><label>Domain<select value={row.domain} onChange={e=>setItems(old=>old.map(item=>item.id===row.id?{...item,domain:e.target.value}:item))}>{["general","tax","legal","school","business"].map(value=><option key={value}>{value}</option>)}</select></label><label>Notes<input value={row.notes??""} onChange={e=>setItems(old=>old.map(item=>item.id===row.id?{...item,notes:e.target.value}:item))}/></label><div><button className="admin-secondary" type="button" onClick={()=>void save(row)}>Save</button><button className="icon-button danger" type="button" aria-label={`Delete ${row.en}`} onClick={()=>void remove(row)}><Trash2 size={15}/></button></div></article>)}</div>
  </section>
}
