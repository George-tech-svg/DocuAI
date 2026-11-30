import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ArrowLeft, Building2, MailPlus, RefreshCw, Trash2, Users } from 'lucide-react';
import { getErrorMessage, request } from './api';
import { HelpLink } from './HelpSystem';

type Organization = { id: string; name: string; type: string; role: 'owner'|'admin'|'member'|'viewer'; member_count?: number; retention_days?:number|null };
type Member = { id: string; user_id: string; name: string; email: string; role: string; joined_at: string };
type AuditEvent = { id: string; action: string; resource_type: string; details: Record<string,string>; actor_name: string; actor_email: string|null; created_at: string };
type OrgExport = {id:string;status:string;error:string|null;created_at:string;expires_at:string|null;download_url:string|null};
const typeLabels: Record<string,string> = { business:'Business', school:'School', sacco:'Savings group', ngo:'Community group', law_firm:'Law office', other:'Other' };
const roleLabels: Record<string,string> = { owner:'Owner', admin:'Manager', member:'Member', viewer:'Can view' };
const activityLabels: Record<string,string> = { organization_created:'Team created', member_joined:'Person joined', retention_policy_changed:'Automatic deletion setting changed', member_invited:'Invite sent', member_role_changed:'Access changed', member_removed:'Person removed', export_created:'Download prepared' };

export default function OrganizationsPage({ token, selectedId, onSelect, onBack, onBilling }: { token:string; selectedId:string; onSelect:(id:string)=>void; onBack:()=>void; onBilling:(id:string)=>void }) {
  const [organizations,setOrganizations]=useState<Organization[]>([]); const [members,setMembers]=useState<Member[]>([]); const [activity,setActivity]=useState<AuditEvent[]>([]);
  const [exports,setExports]=useState<OrgExport[]>([]);
  const [name,setName]=useState(''); const [type,setType]=useState('business'); const [email,setEmail]=useState(''); const [role,setRole]=useState('member'); const [error,setError]=useState(''); const [notice,setNotice]=useState(''); const [busy,setBusy]=useState(false); const [refreshing,setRefreshing]=useState(false);
  const [retentionDays,setRetentionDays]=useState('');
  const refreshGeneration=useRef(0);
  const selected=organizations.find(o=>o.id===selectedId) ?? organizations[0];
  async function refresh(preferredId = selectedId){
    const generation=++refreshGeneration.current;
    setRefreshing(true);setError('');
    try{
      const list=await request<Organization[]>('/organizations',token);
      if(generation!==refreshGeneration.current)return;
      setOrganizations(list);
      const current=list.find(o=>o.id===preferredId)??list[0];
      if((current?.id??'')!==selectedId)onSelect(current?.id??'');
      if(current){
        const [membersResult,activityResult]=await Promise.all([
          request<Member[]>(`/organizations/${current.id}/members`,token),
          request<AuditEvent[]>(`/organizations/${current.id}/activity`,token),
        ]);
        const exportResult=current.role==='owner'?await request<{items:OrgExport[]}>(`/privacy/organizations/${current.id}/exports`,token):null;
        if(generation!==refreshGeneration.current)return;
        setMembers(membersResult);setActivity(activityResult);setExports(exportResult?.items??[]);
      }else{setMembers([]);setActivity([]);setExports([]);}
    }catch(e){if(generation===refreshGeneration.current)setError(getErrorMessage(e));}
    finally{if(generation===refreshGeneration.current)setRefreshing(false);}
  }
  useEffect(()=>{void refresh();},[token,selectedId]);
  useEffect(()=>{setRetentionDays(selected?.retention_days ? String(selected.retention_days) : '');},[selected?.id,selected?.retention_days]);
  async function create(event:FormEvent){event.preventDefault();setBusy(true);setError('');setNotice('');try{const org=await request<Organization>('/organizations',token,{method:'POST',body:JSON.stringify({name,type})});setName('');onSelect(org.id);await refresh(org.id);setNotice('Team created. You are the owner.');}catch(e){setError(getErrorMessage(e));}finally{setBusy(false);}}
  async function invite(event:FormEvent){event.preventDefault();if(!selected)return;setBusy(true);setError('');setNotice('');try{const result=await request<{message:string}>(`/organizations/${selected.id}/invites`,token,{method:'POST',body:JSON.stringify({email,role})});setNotice(result.message);setEmail('');await refresh();}catch(e){const message=getErrorMessage(e);setError(message.includes('SMTP_HOST')?'Invites are not set up yet. Please contact support.':message);}finally{setBusy(false);}}
  async function changeRole(member:Member,next:string){if(!selected)return;try{await request(`/organizations/${selected.id}/members/${member.id}`,token,{method:'PATCH',body:JSON.stringify({role:next})});await refresh();}catch(e){setError(getErrorMessage(e));}}
  async function remove(member:Member){if(!selected||!window.confirm(`Remove ${member.name} from ${selected.name}?`))return;try{await request(`/organizations/${selected.id}/members/${member.id}`,token,{method:'DELETE'});await refresh();}catch(e){setError(getErrorMessage(e));}}
  async function saveRetention(event:FormEvent){event.preventDefault();if(!selected)return;setBusy(true);try{const value=retentionDays?Number(retentionDays):null;await request(`/organizations/${selected.id}/retention`,token,{method:'PATCH',body:JSON.stringify({retention_days:value})});setNotice(value?`Files and chats older than ${value} days will be deleted automatically.`:'Automatic deletion is off.');await refresh();}catch(e){setError(getErrorMessage(e));}finally{setBusy(false);}}
  async function deleteOrg(){if(!selected||selected.role!=='owner')return;const confirmation=window.prompt(`This will permanently delete ${selected.name}, its folders, files, and chats. Type DELETE ${selected.name} to confirm.`);if(confirmation!==`DELETE ${selected.name}`)return;try{const result=await request<{status:string}>(`/privacy/organizations/${selected.id}`,token,{method:'DELETE',body:JSON.stringify({confirmation})});setNotice(result.status==='queued'?'Team deletion requested. Cleanup is in progress.':'Team deleted.');await refresh();}catch(e){setError(getErrorMessage(e));}}
  async function exportOrg(){if(!selected||selected.role!=='owner')return;setBusy(true);setError('');try{await request<{id:string}>(`/privacy/organizations/${selected.id}/exports`,token,{method:'POST'});setNotice('A download of this team’s files and chats is being prepared.');await refresh();}catch(e){setError(getErrorMessage(e));}finally{setBusy(false);}}
  return <main className="organization-page"><header className="organization-header"><button className="legal-back" onClick={onBack}><ArrowLeft size={17}/> Back to folders</button><div><div className="help-section-heading"><h1><Building2/> Teams</h1><HelpLink helpId="org.list"/></div><p>Share folders, invite people, and manage payments.</p></div><button className="admin-secondary" onClick={()=>void refresh()} disabled={refreshing}><RefreshCw size={15}/> {refreshing?'Refreshing…':'Refresh list'}</button></header>
    {error&&<p className="admin-error" role="alert">{error}</p>}{notice&&<p className="billing-message" role="status">{notice}</p>}
    <div className={`organization-layout${selected?'':' organization-layout-no-selection'}`}><aside className="organization-list"><h2>Your teams</h2>{organizations.map(org=><button key={org.id} className={selected?.id===org.id?'selected':''} onClick={()=>onSelect(org.id)}><strong>{org.name}</strong><span>{typeLabels[org.type]??org.type} · {roleLabels[org.role]??org.role}</span></button>)}{organizations.length===0&&<p className="muted">No teams yet.</p>}
      <form onSubmit={(e)=>void create(e)}><div className="help-section-heading"><h3>Create a team</h3></div><label>Team name<input required minLength={2} maxLength={180} value={name} onChange={e=>setName(e.target.value)}/></label><label>Team type<select value={type} onChange={e=>setType(e.target.value)}>{Object.entries(typeLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><button className="admin-primary" disabled={busy}>{busy?'Creating…':'Create team'}</button></form>
    </aside><section className={`organization-main${selected?'':' organization-main-empty'}`}>{selected?<><div className="admin-section-heading"><div><span className="eyebrow">{typeLabels[selected.type]??selected.type} · {roleLabels[selected.role]??selected.role}</span><div className="help-section-heading"><h2>{selected.name}</h2></div><p>Choose this team in the folder list to open its shared folders.</p></div>{selected.role==='owner'&&<div className="organization-buttons"><button className="admin-secondary" onClick={()=>onBilling(selected.id)}>Manage payments</button><button className="danger-button" onClick={()=>void deleteOrg()}><Trash2 size={15}/> Delete team</button></div>}</div>
      {['owner','admin'].includes(selected.role)&&<form className="organization-card retention-policy" onSubmit={(e)=>void saveRetention(e)}><div className="help-section-heading"><h3>Automatic deletion</h3></div><p>Choose when to delete old files and chats automatically. Deleted files cannot be recovered.</p><label>Delete after (days)<input type="number" min={1} max={3650} placeholder="Off" value={retentionDays} onChange={e=>setRetentionDays(e.target.value)}/></label><button className="admin-secondary" disabled={busy}>{busy?'Saving…':'Save'}</button></form>}
      {selected.role==='owner'&&<section className="organization-card"><div className="help-section-heading"><h3>Download team data</h3></div><p>Prepare a copy of this team’s folders, files, chats, and details.</p><button className="admin-secondary" type="button" disabled={busy} onClick={()=>void exportOrg()}>{busy?'Preparing…':'Prepare download'}</button><div className="privacy-export-list">{exports.map(item=><p key={item.id}><strong>{item.status==='ready'?'Ready':item.status==='failed'?'Failed':'Preparing'}</strong> · {new Date(item.created_at).toLocaleString()} {item.error&&<span className="error"> · {item.error}</span>}{item.download_url&&<a href={item.download_url} rel="noreferrer">Download</a>}</p>)}</div></section>}
      <section className="organization-card"><div className="help-section-heading"><h3><Users size={17}/> People ({members.length})</h3></div><div className="admin-list">{members.map(member=><article className="admin-row" key={member.id}><div className="admin-row-main"><strong>{member.name}</strong><span>{member.email} · joined {new Date(member.joined_at).toLocaleDateString()}</span></div><div className="organization-member-actions">{member.role==='owner'?<strong>Owner</strong>:<><select aria-label={`Access for ${member.name}`} value={member.role} disabled={!['owner','admin'].includes(selected.role)} onChange={e=>void changeRole(member,e.target.value)}><option value="admin">Manager</option><option value="member">Member</option><option value="viewer">Can view</option></select><button className="icon-button danger" title={`Remove ${member.name}`} disabled={!['owner','admin'].includes(selected.role)} onClick={()=>void remove(member)}><Trash2 size={15}/></button></>}</div></article>)}</div></section>
      {['owner','admin'].includes(selected.role)&&<form className="organization-invite" onSubmit={(e)=>void invite(e)}><div className="help-section-heading"><h3><MailPlus size={17}/> Invite someone</h3></div><label>Email address<input required type="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="colleague@example.com"/></label><label>Access<select value={role} onChange={e=>setRole(e.target.value)}><option value="member">Can add files and chat</option><option value="viewer">Can view files and chat</option>{selected.role==='owner'&&<option value="admin">Can manage people and folders</option>}</select></label><button className="admin-primary" disabled={busy}>{busy?'Sending…':'Send invite'}</button><p>Invites work for 7 days and only for the email entered here.</p></form>}
      <section className="organization-card"><div className="help-section-heading"><h3>Recent changes</h3></div><div className="admin-list">{activity.slice(0,30).map(item=><article className="admin-row" key={item.id}><div className="admin-row-main"><strong>{activityLabels[item.action]??item.action.replaceAll('_',' ')}</strong><span>{item.actor_name}{item.actor_email?` · ${item.actor_email}`:''}</span>{item.details?.filename&&<small>{item.details.filename}</small>}</div><time>{new Date(item.created_at).toLocaleString()}</time></article>)}{activity.length===0&&<p className="muted">No changes yet.</p>}</div></section>
    </>:<p>Create a team using the form.</p>}</section></div>
  </main>;
}
