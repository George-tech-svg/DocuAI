import { useEffect, useState } from 'react';
import { request } from './api';

const LINKS = [
  ['Terms of Service','terms-of-service'],['Privacy Policy','privacy-policy'],
  ['Cookies','cookies-local-storage'],['AI and Accuracy','ai-accuracy'],
  ['Billing and Refunds','billing-refunds'],['Data Rights','data-rights-deletion'],
];

export function PoliciesFooter(){return <footer className="policies-global-footer" aria-label="Policy and help links"><div>{LINKS.map(([label,slug])=><a key={slug} href={`/policies/${slug}`}>{label}</a>)}<a href="/policies">All policies</a><a href="/help">Help Center</a><a href="/policies/complaints-contact">Contact</a></div></footer>}

export function CookieStorageNotice(){
  const [open,setOpen]=useState(()=>localStorage.getItem('documind_storage_notice_ok')!=='true');
  if(!open)return null;
  return <aside className="policy-cookie-notice" aria-label="Cookies and local storage notice"><p>DocuMind stores sign-in and security cookies, plus browser settings. No advertising tracking is added.</p><div><button type="button" onClick={()=>{localStorage.setItem('documind_storage_notice_ok','true');setOpen(false)}}>OK</button><a href="/policies/cookies-local-storage">Learn more</a></div></aside>
}

export function PolicyAcceptancePrompt(){
  const [slug,setSlug]=useState('');const [title,setTitle]=useState('Policy');const [checked,setChecked]=useState(false);const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  useEffect(()=>{const onRequired=(event:Event)=>{const detail=(event as CustomEvent<{slug:string}>).detail;setSlug(detail.slug);setChecked(false);setError('');void request<{title:string}>(`/policies/${detail.slug}?lang=en`).then(result=>setTitle(result.title)).catch(()=>setTitle('Required policy'))};window.addEventListener('documind:policy-required',onRequired);return()=>window.removeEventListener('documind:policy-required',onRequired)},[]);
  if(!slug)return null;
  async function accept(){if(!checked)return;setBusy(true);setError('');try{await request('/policies/accept','',{method:'POST',body:JSON.stringify({slugs:[slug]})});setSlug('');setNotice('Policy accepted. Please retry your action.');window.setTimeout(()=>setNotice(''),6000)}catch(e){setError(e instanceof Error?e.message:'Could not save acceptance.')}finally{setBusy(false)}}
  return <>{notice&&<p role="status" className="policy-accepted-notice">{notice}</p>}{slug&&<div className="policy-consent-overlay"><section role="dialog" aria-modal="true" aria-labelledby="required-policy-title" className="policy-consent-dialog"><h2 id="required-policy-title">Please review this policy</h2><p><strong>{title}</strong> is needed for this feature.</p><a href={`/policies/${slug}`} target="_blank" rel="noreferrer">Read the full policy</a><label><input type="checkbox" checked={checked} onChange={e=>setChecked(e.target.checked)}/> I have read and accept this policy.</label>{error&&<p role="alert" className="policy-error">{error}</p>}<div><button type="button" onClick={()=>setSlug('')}>Cancel</button><button type="button" disabled={!checked||busy} onClick={()=>void accept()}>{busy?'Saving…':'Accept policy'}</button></div></section></div>}</>
}
