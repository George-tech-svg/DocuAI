import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { BookOpen, ChevronRight, HelpCircle, Search, X, Minus, Send, ThumbsUp, ThumbsDown } from "lucide-react";
import { request } from "./api";
import AssistantMessage from "./AssistantMessage";
import { CookieStorageNotice, PoliciesFooter, PolicyAcceptancePrompt } from "./PolicyShared";
import { HELP_AREAS, HELP_IDS, HELP_REGISTRY } from "./helpRegistry";
import type { HelpArea, HelpId, HelpLanguage } from "./helpRegistry";

type HelpContextValue = {
  activeHelpId: HelpId | null;
  assistantOpen: boolean;
  assistantMinimized: boolean;
  pendingHelpId: HelpId | null;
  chatScreenOpen: boolean;
  language: HelpLanguage;
  openHelp: (helpId: HelpId, trigger?: HTMLElement | null) => void;
  closeHelp: () => void;
  openAssistant: (trigger?: HTMLElement | null) => void;
  closeAssistant: () => void;
  minimizeAssistant: () => void;
  restoreAssistant: () => void;
  switchAssistantSection: () => void;
  showFullHelp: (helpId: HelpId) => void;
  setChatScreenOpen: (open: boolean) => void;
  setCurrentHelpId: (helpId: HelpId) => void;
  setLanguage: (language: HelpLanguage) => void;
  hydrateLanguage: (language: HelpLanguage) => void;
  openHelpCenter: () => void;
};
const HelpContext = createContext<HelpContextValue | null>(null);

export function useHelp() {
  const value = useContext(HelpContext);
  if (!value) throw new Error("useHelp must be used within HelpProvider.");
  return value;
}

function useDialogBehavior(open: boolean, onClose: () => void, dialogRef: React.RefObject<HTMLElement>, restoreRef?: React.RefObject<HTMLElement | null>, lockBody = true) {
  useEffect(() => {
    if (!open) return;
    const oldOverflow = document.body.style.overflow;
    if (lockBody) document.body.style.overflow = "hidden";
    const focusable = () => dialogRef.current?.querySelectorAll<HTMLElement>('button:not([disabled]),a[href],input:not([disabled]),textarea:not([disabled]),select:not([disabled]),[tabindex]:not([tabindex="-1"])') ?? [];
    window.setTimeout(() => focusable()[0]?.focus(), 0);
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); onClose(); return; }
      if (event.key !== "Tab") return;
      const items = [...focusable()];
      if (!items.length) { event.preventDefault(); dialogRef.current?.focus(); return; }
      const first = items[0]; const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", keydown);
    return () => {
      if (lockBody) document.body.style.overflow = oldOverflow;
      window.removeEventListener("keydown", keydown);
      window.setTimeout(() => restoreRef?.current?.focus(), 0);
    };
  }, [open, onClose, dialogRef, restoreRef, lockBody]);
}

export function HelpProvider({ children }: { children: ReactNode }) {
  const [activeHelpId, setActiveHelpId] = useState<HelpId | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [assistantMinimized, setAssistantMinimized] = useState(false);
  const [pendingHelpId, setPendingHelpId] = useState<HelpId | null>(null);
  const [chatScreenOpen, setChatScreenOpen] = useState(false);
  const [language, setLanguageState] = useState<HelpLanguage>(() => localStorage.getItem("documind_help_language") === "sw" ? "sw" : "en");
  const triggerRef = useRef<HTMLElement | null>(null);
  const activeHelpIdRef = useRef(activeHelpId);
  const assistantOpenRef = useRef(assistantOpen);
  activeHelpIdRef.current = activeHelpId;
  assistantOpenRef.current = assistantOpen;
  const setLanguage = useCallback((next: HelpLanguage) => {
    setLanguageState(next);
    localStorage.setItem("documind_help_language", next);
    window.dispatchEvent(new CustomEvent("documind:help-language", { detail: next }));
  }, []);
  const hydrateLanguage = useCallback((next: HelpLanguage) => {
    setLanguageState(next);
    localStorage.setItem("documind_help_language", next);
  }, []);
  const openHelp = useCallback((helpId: HelpId, trigger?: HTMLElement | null) => {
    if (assistantOpen) { setPendingHelpId(helpId); return; }
    if (!drawerOpen) triggerRef.current = trigger ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    setActiveHelpId(helpId);
    setDrawerOpen(true);
    setAssistantOpen(false);
  }, [assistantOpen, drawerOpen]);
  const closeHelp = useCallback(() => setDrawerOpen(false), []);
  const openAssistant = useCallback((trigger?: HTMLElement | null) => {
    if (trigger && !trigger.closest(".help-drawer")) triggerRef.current = trigger;
    setActiveHelpId((id) => id ?? "help.assistant");
    setDrawerOpen(false);
    setAssistantOpen(true);
    setAssistantMinimized(false);
    setPendingHelpId(null);
  }, []);
  const closeAssistant = useCallback(() => { setAssistantOpen(false); setAssistantMinimized(false); setPendingHelpId(null); }, []);
  const minimizeAssistant = useCallback(() => setAssistantMinimized(true), []);
  const restoreAssistant = useCallback(() => setAssistantMinimized(false), []);
  const switchAssistantSection = useCallback(() => { if (pendingHelpId) setActiveHelpId(pendingHelpId); setPendingHelpId(null); }, [pendingHelpId]);
  const setCurrentHelpId = useCallback((helpId: HelpId) => {
    if (assistantOpenRef.current && activeHelpIdRef.current !== helpId) setPendingHelpId(helpId);
    else if (!assistantOpenRef.current) setActiveHelpId(helpId);
  }, []);
  const showFullHelp = useCallback((helpId: HelpId) => { setAssistantOpen(false); setAssistantMinimized(false); setPendingHelpId(null); setActiveHelpId(helpId); setDrawerOpen(true); }, []);
  const openHelpCenter = useCallback(() => {
    if (window.location.pathname !== "/help") window.history.pushState({}, "", "/help");
    window.dispatchEvent(new PopStateEvent("popstate"));
    setDrawerOpen(false);
  }, []);
  const context = useMemo(() => ({ activeHelpId, assistantOpen, assistantMinimized, pendingHelpId, chatScreenOpen, language, openHelp, closeHelp, openAssistant, closeAssistant, minimizeAssistant, restoreAssistant, switchAssistantSection, showFullHelp, setChatScreenOpen, setCurrentHelpId, setLanguage, hydrateLanguage, openHelpCenter }), [activeHelpId, assistantOpen, assistantMinimized, pendingHelpId, chatScreenOpen, language, openHelp, closeHelp, openAssistant, closeAssistant, minimizeAssistant, restoreAssistant, switchAssistantSection, showFullHelp, setCurrentHelpId, setLanguage, hydrateLanguage, openHelpCenter]);
  return <HelpContext.Provider value={context}>{children}{!chatScreenOpen && <PoliciesFooter/>}<CookieStorageNotice/><PolicyAcceptancePrompt/><HelpDrawer open={drawerOpen} triggerRef={triggerRef}/><HelpAssistantDialog triggerRef={triggerRef}/>{!chatScreenOpen && (!assistantOpen || assistantMinimized) && <HelpAssistantLauncher/>}</HelpContext.Provider>;
}

function helpActionPhrase(language: HelpLanguage) {
  const mobile = window.matchMedia("(max-width: 767px)").matches;
  if (language === "sw") return mobile ? "Gusa mada kufungua" : "Bofya mada kufungua";
  return mobile ? "Tap a topic to open it" : "Click a topic to open it";
}

export function HelpLink({ helpId }: { helpId: HelpId }) {
  const { openHelp, language, setCurrentHelpId } = useHelp();
  useEffect(() => { setCurrentHelpId(helpId); }, [helpId, setCurrentHelpId]);
  const title = HELP_REGISTRY[helpId][language].title;
  return <button className="section-help-link" type="button" aria-label={`Help: ${title}`} title={`Help: ${title}`} onClick={(event) => openHelp(helpId, event.currentTarget)}><HelpCircle size={16}/><span>Help</span></button>;
}

export function HelpAssistantTrigger() {
  const { openAssistant, language } = useHelp();
  return <button className="header-help-assistant-trigger" type="button" aria-label={language === "en" ? "Ask the help assistant" : "Uliza msaidizi wa usaidizi"} title={language === "en" ? "Ask the help assistant" : "Uliza msaidizi wa usaidizi"} onClick={(event) => openAssistant(event.currentTarget)}><HelpCircle size={18}/></button>;
}

function HelpDrawer({ open, triggerRef }: { open: boolean; triggerRef: React.RefObject<HTMLElement | null> }) {
  const { activeHelpId, closeHelp, language, setLanguage, openHelp, openAssistant, openHelpCenter } = useHelp();
  const dialogRef = useRef<HTMLElement>(null);
  const close = useCallback(() => closeHelp(), [closeHelp]);
  useDialogBehavior(open && !!activeHelpId, close, dialogRef, triggerRef);
  if (!open || !activeHelpId) return null;
  const entry = HELP_REGISTRY[activeHelpId][language];
  const other = language === "en" ? "sw" : "en";
  const ui = language === "en"
    ? { language: "Language", what: "What this is", how: "How to use it", tips: "Tips", watch: "Watch out", related: "Related help", assistant: "Ask the help assistant about this section", close: "Close", center: "Open Help Center" }
    : { language: "Lugha", what: "Maana ya sehemu hii", how: "Jinsi ya kuitumia", tips: "Vidokezo", watch: "Tahadhari", related: "Usaidizi unaohusiana", assistant: "Uliza msaidizi kuhusu sehemu hii", close: "Funga", center: "Fungua Kituo cha Usaidizi" };
  return <div className="help-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
    <section ref={dialogRef} className="help-drawer" role="dialog" aria-modal="true" aria-labelledby="section-help-title" tabIndex={-1}>
      <div className="help-sheet-handle" aria-hidden="true"><span/></div>
      <header className="help-drawer-header">
        <label>{ui.language}<select aria-label={ui.language} value={language} onChange={(event) => setLanguage(event.target.value as HelpLanguage)}><option value="en">English</option><option value="sw">Kiswahili</option></select></label>
        <button type="button" className="help-close" onClick={close} aria-label={ui.close}><X size={20}/><span>{ui.close}</span></button>
      </header>
      <div className="help-drawer-content">
        <h2 id="section-help-title">{entry.title}</h2>
        <section><h3>{ui.what}</h3><p>{entry.whatItIs}</p><p>{entry.whenToUse}</p></section>
        <section><h3>{ui.how}</h3><ol>{entry.steps.map((step, index) => <li key={index}>{step}</li>)}</ol></section>
        {entry.tips.length > 0 && <section><h3>{ui.tips}</h3><ul>{entry.tips.map((tip) => <li key={tip}>{tip}</li>)}</ul></section>}
        {entry.watchOut.length > 0 && <section><h3>{ui.watch}</h3><ul>{entry.watchOut.map((warning) => <li key={warning}>{warning}</li>)}</ul></section>}
        {entry.related.length > 0 && <section><h3>{ui.related}</h3><div className="help-related">{entry.related.map((relatedId) => <button key={relatedId} type="button" onClick={(event) => openHelp(relatedId as HelpId, event.currentTarget)}>{HELP_REGISTRY[relatedId as HelpId][language].title}<ChevronRight size={15}/></button>)}</div></section>}
      </div>
      <footer className="help-drawer-actions">
        <button type="button" className="help-ask-button" onClick={(event) => openAssistant(event.currentTarget)}>{ui.assistant}</button>
        <button type="button" className="help-drawer-close-button" onClick={close}>{ui.close}</button>
        <button type="button" className="help-center-shortcut" onClick={openHelpCenter}>{ui.center}</button>
      </footer>
    </section>
  </div>;
}

function HelpAssistantDialog({ triggerRef }: { triggerRef: React.RefObject<HTMLElement | null> }) {
  const { activeHelpId, assistantOpen, assistantMinimized, pendingHelpId, chatScreenOpen, closeAssistant, minimizeAssistant, switchAssistantSection, showFullHelp, openHelp, language, setLanguage } = useHelp();
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<{role:"user"|"assistant";content:string;interactionId?:string;helpful?:boolean|null;suggestedQuestions?:string[];relatedHelpIds?:HelpId[]}[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLElement>(null);
  const [viewportBottom, setViewportBottom] = useState(0);
  const dragStart = useRef<number | null>(null);
  const close = useCallback(() => closeAssistant(), [closeAssistant]);
  const mobileSheet = window.matchMedia("(max-width: 767px)").matches;
  useEffect(() => {
    setMessages([]);
    setQuestion("");
    setError("");
  }, [activeHelpId, language]);
  useDialogBehavior(assistantOpen && !assistantMinimized, close, dialogRef, triggerRef, mobileSheet);
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const update = () => setViewportBottom(Math.max(0, window.innerHeight - viewport.offsetTop - viewport.height));
    update(); viewport.addEventListener("resize", update); viewport.addEventListener("scroll", update);
    return () => { viewport.removeEventListener("resize", update); viewport.removeEventListener("scroll", update); };
  }, [assistantOpen]);
  if (!assistantOpen || !activeHelpId || assistantMinimized) return null;
  const current = HELP_REGISTRY[activeHelpId][language];
  async function ask(value: string) {
    if (busy || value.trim().length < 2) return;
    const userMessage = {role:"user" as const,content:value.trim()};
    const history = [...messages, userMessage].slice(-6).map(({role,content})=>({role,content}));
    setMessages((old)=>[...old,userMessage]); setQuestion("");
    setBusy(true); setError("");
    try {
      const result = await request<{answer:string;interaction_id:string;suggested_questions:string[];related_help_ids:HelpId[]}>("/help/ask", "", {method:"POST",body:JSON.stringify({help_id:activeHelpId,question:value.trim(),language,history})});
      setMessages((old)=>[...old,{role:"assistant",content:result.answer,interactionId:result.interaction_id,helpful:null,suggestedQuestions:result.suggested_questions,relatedHelpIds:result.related_help_ids}]);
    } catch (err) { setError(err instanceof Error ? err.message : (language === "en" ? "Could not get help. Try again." : "Usaidizi haukupatikana. Jaribu tena.")); }
    finally { setBusy(false); }
  }
  async function saveFeedback(message: typeof messages[number], helpful: boolean) {
    if (!message.interactionId) return;
    try { await request("/help/feedback", "", {method:"POST",body:JSON.stringify({interaction_id:message.interactionId,helpful})}); setMessages((old)=>old.map((item)=>item.interactionId===message.interactionId?{...item,helpful}:item)); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not save feedback."); }
  }
  function openMainAssistant() { close(); window.dispatchEvent(new CustomEvent("documind:open-main-assistant", {detail:{helpId:activeHelpId}})); }
  return <section ref={dialogRef} className={`help-assistant-dialog${chatScreenOpen?" help-assistant-dialog-chat":""}`} style={mobileSheet?{bottom:`${viewportBottom}px`}:undefined} role="dialog" aria-modal={mobileSheet} aria-labelledby="help-assistant-title" tabIndex={-1}>
      <div className="help-sheet-handle" aria-label="Drag down to close help" onPointerDown={(event)=>{dragStart.current=event.clientY;}} onPointerUp={(event)=>{if(dragStart.current!==null&&event.clientY-dragStart.current>80)close();dragStart.current=null;}}><span/></div>
      <header><div><h2 id="help-assistant-title">{language === "en" ? `Help: ${current.title}` : `Usaidizi: ${current.title}`}</h2></div><div className="help-assistant-header-actions"><div className="help-language-toggle" aria-label="Help language"><button type="button" aria-pressed={language==="en"} onClick={()=>setLanguage("en")}>EN</button><button type="button" aria-pressed={language==="sw"} onClick={()=>setLanguage("sw")}>SW</button></div><button type="button" aria-label={language === "en" ? "Minimize" : "Punguza"} onClick={minimizeAssistant}><Minus/></button><button type="button" aria-label={language === "en" ? "Close" : "Funga"} onClick={close}><X/></button></div></header>
      <div className="help-assistant-scroll">
        <p className="help-greeting">{language === "en" ? "Hi! Ask me about this page." : "Habari! Niulize kuhusu ukurasa huu."}</p>
        {pendingHelpId && <div className="help-section-switch" role="status"><p>{language === "en" ? `You are now in ${HELP_REGISTRY[pendingHelpId][language].title}. Switch help to this section?` : `Uko kwenye ${HELP_REGISTRY[pendingHelpId][language].title}. Badilisha usaidizi uende sehemu hii?`}</p><button type="button" onClick={()=>{setMessages([]);setQuestion("");switchAssistantSection();}}>{language === "en" ? "Switch help" : "Badilisha usaidizi"}</button></div>}
        <div className="help-quick-questions">{current.quickQuestions.slice(0,3).map((item) => <button type="button" key={item} disabled={busy} onClick={() => void ask(item)}>{item}</button>)}</div>
        <div className="help-conversation" aria-live="polite">{messages.map((message,index)=><article key={`${message.interactionId??message.role}-${index}`} className={`help-message help-message-${message.role}`}>
          {message.role==="user"?<p>{message.content}</p>:<><AssistantMessage content={message.content}/>{!!message.suggestedQuestions?.length&&<div className="help-followups">{message.suggestedQuestions.map((suggestion)=><button type="button" key={suggestion} onClick={()=>void ask(suggestion)}>{suggestion}</button>)}</div>}{!!message.relatedHelpIds?.length&&<div className="help-followups">{message.relatedHelpIds.map((id)=><button type="button" key={id} onClick={()=>openHelp(id)}>{HELP_REGISTRY[id][language].title}</button>)}</div>}<div className="help-feedback"><span>{language==="en"?"Did this help?":"Je, hii imesaidia?"}</span><button type="button" aria-label={language==="en"?"Yes, this helped":"Ndiyo, imesaidia"} aria-pressed={message.helpful===true} onClick={()=>void saveFeedback(message,true)}><ThumbsUp size={15}/> {language==="en"?"Yes":"Ndiyo"}</button><button type="button" aria-label={language==="en"?"No, this did not help":"Hapana, haikusaidia"} aria-pressed={message.helpful===false} onClick={()=>void saveFeedback(message,false)}><ThumbsDown size={15}/> {language==="en"?"No":"Hapana"}</button></div>{message.helpful===false&&<div className="help-no-actions"><button type="button" onClick={()=>showFullHelp(activeHelpId)}>{language==="en"?"Show me the full help":"Nionyeshe usaidizi wote"}</button><button type="button" onClick={openMainAssistant}>{language==="en"?"Ask the main assistant":"Uliza msaidizi mkuu"}</button></div>}</>}
        </article>)}</div>
        {error && <p role="alert" className="help-error">{error}</p>}
      </div>
      <form className="help-assistant-compose" onSubmit={(event)=>{event.preventDefault();void ask(question);}}><label className="visually-hidden" htmlFor="help-assistant-question">{language === "en" ? "Type your question" : "Andika swali lako"}</label><input id="help-assistant-question" value={question} maxLength={1000} onChange={(event)=>setQuestion(event.target.value)} placeholder={language==="en"?"Type your question":"Andika swali lako"}/><button type="submit" aria-label={language==="en"?"Send question":"Tuma swali"} disabled={busy||question.trim().length<2}>{busy?"…":<Send size={18}/>}</button><small>{language==="en"?"This guide explains the app. It does not read your documents.":"Mwongozo huu unaeleza programu. Hausomi hati zako."}</small></form>
    </section>;
}

function HelpAssistantLauncher() {
  const { activeHelpId, assistantOpen, assistantMinimized, openAssistant, restoreAssistant, language } = useHelp();
  if (assistantOpen && !assistantMinimized) return null;
  const entry = HELP_REGISTRY[activeHelpId ?? "help.assistant"][language];
  return <button className="help-assistant-launcher" type="button" aria-label={assistantOpen ? "Restore help assistant" : `Ask for help about ${entry.title}`} onClick={assistantOpen ? restoreAssistant : (event)=>openAssistant(event.currentTarget)}><HelpCircle size={22}/></button>;
}

export function HelpCenterPage({ onBack, onOpenPolicies }: { onBack: () => void; onOpenPolicies: () => void }) {
  const { language, openHelp } = useHelp();
  const [query, setQuery] = useState("");
  const filtered = HELP_IDS.filter((id) => {
    const record = HELP_REGISTRY[id];
    const content = record[language];
    const haystack = `${content.title} ${content.whatItIs} ${id}`.toLowerCase();
    return haystack.includes(query.trim().toLowerCase());
  });
  const labels: Record<HelpArea, string> = {
    "Getting started": language === "en" ? "Getting started" : "Kuanza",
    "My documents": language === "en" ? "My documents" : "Hati zangu",
    "Chat": language === "en" ? "Chat" : "Mazungumzo",
    "Library": language === "en" ? "Library" : "Maktaba",
    "Dates": language === "en" ? "Dates" : "Tarehe",
    "Organizations": language === "en" ? "Organizations" : "Mashirika",
    "Billing": language === "en" ? "Billing" : "Malipo",
    "Tools": language === "en" ? "Tools" : "Zana",
    "Account and privacy": language === "en" ? "Account and privacy" : "Akaunti na faragha",
    "Automations": language === "en" ? "Automations" : "Otomatiki",
    "School": language === "en" ? "School" : "Shule",
    "Legal": language === "en" ? "Legal" : "Kisheria",
    "Admin": language === "en" ? "Admin" : "Usimamizi",
  };
  return <main className="help-center-page">
    <header className="help-center-header"><button type="button" onClick={onBack}>← {language === "en" ? "Back" : "Rudi"}</button><div><BookOpen/><h1>{language === "en" ? "Help Center" : "Kituo cha Usaidizi"}</h1></div><button className="help-policy-link" type="button" onClick={onOpenPolicies}>{language === "en" ? "Policies hub" : "Sera za huduma"}</button></header>
    <label className="help-search"><Search size={18}/><span className="visually-hidden">{language === "en" ? "Search help topics" : "Tafuta mada za usaidizi"}</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={language === "en" ? "Search help topics" : "Tafuta mada za usaidizi"}/></label>
    <div className="help-center-groups">{HELP_AREAS.map((area) => {
      const ids = filtered.filter((id) => HELP_REGISTRY[id].area === area);
      if (!ids.length) return null;
      return <section key={area}><h2>{labels[area]}</h2><div>{ids.map((id) => <button type="button" key={id} title={helpActionPhrase(language)} onClick={(event) => openHelp(id, event.currentTarget)}><span><strong>{HELP_REGISTRY[id][language].title}</strong><small>{HELP_REGISTRY[id][language].whatItIs}</small></span><ChevronRight size={18}/></button>)}</div></section>;
    })}{!filtered.length && <p>{language === "en" ? "No topics match your search." : "Hakuna mada zinazolingana na utafutaji wako."}</p>}</div>
  </main>;
}
