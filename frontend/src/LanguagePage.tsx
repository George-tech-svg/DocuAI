import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Check, Clipboard, Download, FileText, MoreVertical, Send, Sparkles } from "lucide-react";
import { getErrorMessage, request } from "./api";
import { API_BASE_URL } from "./api";
import { HelpLink } from "./HelpSystem";
import type { DocumentListResponse, DocumentRecord, KnowledgeBase } from "./types";

type Run = { id:string; document_id:string|null; mode:"translate"|"summarise"|"both"; source_lang:string; target_lang:string; detail_level:string; page_from:number|null; page_to:number|null; status:"queued"|"running"|"done"|"failed"; progress:number; result_text:string|null; result_json:{sections:{page_number:number;original:string;translation?:string|null;summary?:string|null}[];summary?:string|null;number_warnings:string[];disclaimer:string;legal_warning?:string|null}|null; number_warnings:string[]; model:string|null; created_at:string };
type Props = { token:string; knowledgeBases:KnowledgeBase[]; initialDocumentId?:string; onBack:()=>void };

export default function LanguagePage({token,knowledgeBases,initialDocumentId,onBack}:Props){
  const [documents,setDocuments]=useState<{doc:DocumentRecord;folder:KnowledgeBase}[]>([]);
  const [documentId,setDocumentId]=useState(initialDocumentId??"");
  const [folderId,setFolderId]=useState("");
  const [pasteMode,setPasteMode]=useState(!initialDocumentId);
  const [text,setText]=useState("");
  const [mode,setMode]=useState<Run["mode"]>("translate");
  const [sourceLang,setSourceLang]=useState("auto");
  const [targetLang,setTargetLang]=useState("sw");
  const [detail,setDetail]=useState("medium");
  const [pageFrom,setPageFrom]=useState("");
  const [pageTo,setPageTo]=useState("");
  const [run,setRun]=useState<Run|null>(null);
  const [tab,setTab]=useState<"translation"|"summary"|"side">("translation");
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [mobileOriginal,setMobileOriginal]=useState(true);
  const [whatsappReady,setWhatsappReady]=useState(false);
  const originalRef=useRef<HTMLDivElement>(null);
  const translatedRef=useRef<HTMLDivElement>(null);
  const syncing=useRef(false);
  const selected=documents.find(item=>item.doc.id===documentId);

  useEffect(()=>{let alive=true;void Promise.all(knowledgeBases.map(async folder=>{
    try{const result=await request<DocumentListResponse>(`/knowledge-bases/${folder.id}/documents`,token);return result.items.map(doc=>({doc,folder}));}catch{return [];}
  })).then(groups=>{if(alive)setDocuments(groups.flat());});return()=>{alive=false};},[knowledgeBases,token]);
  useEffect(()=>{let alive=true;void request<{linked:boolean;opted_in:boolean}>("/channels/whatsapp/link",token).then(status=>{if(alive)setWhatsappReady(status.linked&&status.opted_in)}).catch(()=>{if(alive)setWhatsappReady(false)});return()=>{alive=false}},[token]);
  useEffect(()=>{if(!run||!(run.status==="queued"||run.status==="running"))return;let alive=true;const timer=window.setInterval(()=>{void request<Run>(`/language/runs/${run.id}`,token).then(next=>{if(alive)setRun(next)}).catch(e=>{if(alive)setError(getErrorMessage(e))})},1500);return()=>{alive=false;window.clearInterval(timer)};},[run?.id,run?.status,token]);
  useEffect(()=>{const id=new URLSearchParams(location.search).get("run");if(id)void request<Run>(`/language/runs/${id}`,token).then(setRun).catch(e=>setError(getErrorMessage(e)));},[token]);

  const readyDocuments=useMemo(()=>documents.filter(item=>item.doc.status==="ready"),[documents]);
  async function start(nextMode=mode,nextDetail=detail,nextText=text,forcePaste=false,simplify=false){
    if(loading)return;
    const usePaste=pasteMode||forcePaste;
    if(usePaste&&!nextText.trim()){setError("Paste the text you want to translate or summarise.");return}
    if(!usePaste&&!documentId){setError("Choose a ready document.");return}
    setLoading(true);setError("");setNotice("");
    try{const created=await request<Run>("/language/runs",token,{method:"POST",body:JSON.stringify({mode:nextMode,simplify,source_lang:simplify?targetLang:sourceLang,target_lang:targetLang,detail_level:nextDetail,...(!usePaste?{document_id:documentId}:{}),...(usePaste?{text:nextText}:{}),...(usePaste?{}:pageFrom?{page_from:Number(pageFrom)}:{}),...(usePaste?{}:pageTo?{page_to:Number(pageTo)}:{})})});setRun(created);setTab(nextMode==="summarise"?"summary":"translation");if(created.status==="queued")setNotice("Working on your document. Progress will update here.");}
    catch(e){setError(getErrorMessage(e))}finally{setLoading(false)}
  }
  async function copy(){try{await navigator.clipboard.writeText(run?.result_text??"");setNotice("Copied to clipboard.")}catch{setError("Could not copy this result.")}}
  async function saveToFolder(){if(!run?.result_text||!folderId){setError("Choose a folder first.");return}try{const form=new FormData();form.append("file",new File([run.result_text],"translated-summary.txt",{type:"text/plain"}));await request(`/knowledge-bases/${folderId}/documents`,token,{method:"POST",body:form});setNotice("Saved to the selected folder as a new text document.")}catch(e){setError(getErrorMessage(e))}}
  async function sendWhatsApp(){if(!run?.id)return;try{await request(`/language/runs/${run.id}/send-whatsapp`,token,{method:"POST",body:JSON.stringify({})});setNotice("Sent a short result to your linked WhatsApp.")}catch(e){setError(getErrorMessage(e))}}
  async function download(kind:string){if(!run?.id)return;try{const response=await fetch(`${API_BASE_URL}/language/runs/${run.id}/export.${kind}`,{credentials:"include"});if(!response.ok)throw new Error("The download could not be prepared.");const blob=await response.blob();const url=URL.createObjectURL(blob);const link=document.createElement("a");link.href=url;link.download=`documind-language-${run.id}.${kind}`;document.body.append(link);link.click();link.remove();URL.revokeObjectURL(url)}catch(e){setError(getErrorMessage(e))}}
  function syncScroll(source:"original"|"translation"){if(syncing.current)return;syncing.current=true;const from=source==="original"?originalRef.current:translatedRef.current;const to=source==="original"?translatedRef.current:originalRef.current;if(from&&to){const ratio=from.scrollTop/Math.max(1,from.scrollHeight-from.clientHeight);to.scrollTop=ratio*(to.scrollHeight-to.clientHeight)}requestAnimationFrame(()=>{syncing.current=false})}
  const sections=run?.result_json?.sections??[];
  const hasTranslation=run?.mode!=="summarise";
  const hasSummary=run?.mode!=="translate";
  const translationText=sections.map(p=>`[Page ${p.page_number}]\n${p.translation??""}`).join("\n\n");
  const summaryText=run?.result_json?.summary??sections.map(p=>`[Page ${p.page_number}]\n${p.summary??""}`).join("\n\n");
  return <main className="language-page"><header className="language-header"><button className="admin-back" onClick={onBack}><ArrowLeft size={16}/> Back to folders</button><div><div className="help-section-heading"><h1>Translate and summarise</h1><HelpLink helpId="translate.tool"/></div><p>Translate English and Kiswahili documents, or make a clear summary.</p><a href="/policies/ai-accuracy">Read AI and accuracy policy</a></div></header>
    <section className="language-form" aria-label="Language task options"><div className="language-source-toggle"><button type="button" className={!pasteMode?"active":""} onClick={()=>setPasteMode(false)}>Choose a document</button><button type="button" className={pasteMode?"active":""} onClick={()=>setPasteMode(true)}>Paste text</button></div>
      {!pasteMode?<label>Document<select value={documentId} onChange={e=>{setDocumentId(e.target.value);const found=documents.find(x=>x.doc.id===e.target.value);if(found)setFolderId(found.folder.id)}}><option value="">Choose a ready document</option>{readyDocuments.map(({doc,folder})=><option key={doc.id} value={doc.id}>{doc.original_filename} · {folder.name}</option>)}</select></label>:<label>Text<textarea rows={6} maxLength={100000} value={text} onChange={e=>setText(e.target.value)} placeholder="Paste English or Kiswahili text here"/></label>}
      <div className="language-options"><label>Do<select value={mode} onChange={e=>setMode(e.target.value as Run["mode"])}><option value="translate">Translate</option><option value="summarise">Summarise</option><option value="both">Translate and summarise</option></select></label><label>From<select value={sourceLang} onChange={e=>setSourceLang(e.target.value)}><option value="auto">Auto-detect</option><option value="en">English</option><option value="sw">Kiswahili</option></select></label><label>To<select value={targetLang} onChange={e=>setTargetLang(e.target.value)}><option value="sw">Kiswahili</option><option value="en">English</option></select></label><label>Summary size<select value={detail} onChange={e=>setDetail(e.target.value)}><option value="short">Short</option><option value="medium">Medium</option><option value="detailed">Detailed</option></select></label></div>
      <div className="language-page-range"><label>First page<input type="number" min="1" value={pageFrom} onChange={e=>setPageFrom(e.target.value)} placeholder="All"/></label><label>Last page<input type="number" min="1" value={pageTo} onChange={e=>setPageTo(e.target.value)} placeholder="All"/></label><button className="admin-primary" type="button" disabled={loading} onClick={()=>void start()}>{loading?"Starting…":"Start"}</button></div>{error&&<p role="alert" className="admin-error">{error}</p>}{notice&&<p role="status" className="billing-message">{notice}</p>}</section>
    {run&&<section className="language-result"><div className="language-progress" role="status"><strong>{run.status==="done"?"Complete":run.status==="failed"?"Could not finish":run.status==="queued"?"Waiting to start":"Working on it"}</strong><progress max="100" value={run.progress}/><span>{run.progress}%</span></div>{run.status==="queued"||run.status==="running"?<p>Working on it. Your page progress will appear above.</p>:run.status==="failed"?<p>{run.result_text}</p>:<>
      <div className="language-result-tabs" role="tablist"><button role="tab" aria-selected={tab==="translation"} disabled={!hasTranslation} onClick={()=>setTab("translation")}>Translation</button><button role="tab" aria-selected={tab==="summary"} disabled={!hasSummary} onClick={()=>setTab("summary")}>Summary</button><button role="tab" aria-selected={tab==="side"} disabled={!hasTranslation} onClick={()=>setTab("side")}>Side by side</button></div>
      {tab==="side"?<><div className="language-mobile-toggle"><button type="button" onClick={()=>setMobileOriginal(!mobileOriginal)}>{mobileOriginal?"Show translation":"Show original"}</button></div><div className="language-side-by-side"><div ref={originalRef} className={`language-pane${!mobileOriginal?" mobile-hidden":""}`} onScroll={()=>syncScroll("original")}><h2>Original</h2>{sections.map(p=><article key={p.page_number}><h3>Page {p.page_number}</h3><pre>{p.original}</pre></article>)}</div><div ref={translatedRef} className={`language-pane${mobileOriginal?" mobile-hidden":""}`} onScroll={()=>syncScroll("translation")}><h2>Translation</h2>{sections.map(p=><article key={p.page_number}><h3>Page {p.page_number}</h3><pre>{p.translation}</pre></article>)}</div></div></>:<div className="language-result-text" role="tabpanel"><pre>{tab==="summary"?summaryText:translationText}</pre></div>}
      {run.number_warnings?.length>0&&<p className="language-number-warning" role="alert">Check these numbers or dates against the original: {run.number_warnings.join(", ")}</p>}<p className={`language-disclaimer${run.result_json?.legal_warning?" prominent":""}`}>{run.result_json?.disclaimer??"Machine translation. Not an official or certified translation. For legal, court or government use, ask a certified translator."}</p>
      <div className="language-actions"><button type="button" onClick={()=>void copy()}><Clipboard size={16}/> Copy</button><label>Download<select aria-label="Download format" defaultValue="" onChange={e=>{if(e.target.value)void download(e.target.value)}}><option value="" disabled>Choose format</option><option value="pdf">PDF</option><option value="docx">Word</option><option value="txt">TXT</option></select></label><select aria-label="Folder to save to" value={folderId} onChange={e=>setFolderId(e.target.value)}><option value="">Choose folder</option>{knowledgeBases.map(k=><option key={k.id} value={k.id}>{k.name}</option>)}</select><button type="button" onClick={()=>void saveToFolder()}><FileText size={16}/> Save to folder</button><button type="button" onClick={()=>void start("summarise","short",tab==="summary"?summaryText:translationText,true)}><Sparkles size={16}/> Make shorter</button><button type="button" onClick={()=>void start("translate",detail,tab==="summary"?summaryText:translationText,true,true)}><Sparkles size={16}/> Make simpler</button>{whatsappReady&&<button type="button" onClick={()=>void sendWhatsApp()}><Send size={16}/> Send to WhatsApp</button>}</div>
      <details className="language-more"><summary><MoreVertical size={16}/> More</summary><button type="button" onClick={()=>void copy()}>Copy result</button><label>Download<select aria-label="Download format" defaultValue="" onChange={e=>{if(e.target.value)void download(e.target.value)}}><option value="" disabled>Choose format</option><option value="pdf">PDF</option><option value="docx">Word</option><option value="txt">TXT</option></select></label><label>Save to folder<select aria-label="Folder to save to" value={folderId} onChange={e=>setFolderId(e.target.value)}><option value="">Choose folder</option>{knowledgeBases.map(k=><option key={k.id} value={k.id}>{k.name}</option>)}</select></label><button type="button" onClick={()=>void saveToFolder()}>Save to folder</button><button type="button" onClick={()=>void start("summarise","short",tab==="summary"?summaryText:translationText,true)}>Make shorter</button><button type="button" onClick={()=>void start("translate",detail,tab==="summary"?summaryText:translationText,true,true)}>Make simpler</button>{whatsappReady&&<button type="button" onClick={()=>void sendWhatsApp()}>Send to WhatsApp</button>}</details>
    </>}</section>}
  </main>
}
