import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { ChangeEvent, CSSProperties, FormEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  BookOpen,
  Briefcase,
  Archive,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  CalendarDays,
  Download,
  FileText,
  LogOut,
  Menu,
  MoreVertical,
  Pencil,
  Pin,
  MessageCircle,
  Plus,
  RefreshCw,
  Save,
  Search,
  Send,
  Settings as SettingsIcon,
  ShieldCheck,
  Share2,
  Sparkles,
  Trash2,
  ThumbsUp,
  ThumbsDown,
  Flag,
  Upload,
  X,
} from "lucide-react";

import { getErrorMessage, request, type ChatStreamEvent } from "./api";
import { uploadToCloudinary, type CloudinaryUploadSession } from "./cloudinaryUpload";
import AssistantMessage from "./AssistantMessage";
import WorkspaceFinder, { type ChatSearchHit, type FileSearchHit } from "./WorkspaceFinder";
import { HelpCenterPage, HelpLink, useHelp } from "./HelpSystem";
import PoliciesHubPage from "./PoliciesHubPage";
const AdminDashboard = lazy(() => import("./AdminDashboard"));
const BillingPage = lazy(() => import("./BillingPage"));
const TermsPrivacy = lazy(() => import("./TermsPrivacy"));
const GoogleSignIn = lazy(() => import("./GoogleSignIn"));
const ImportantDates = lazy(() => import("./ImportantDates"));
const WhatsAppSettings = lazy(() => import("./WhatsAppSettings"));
const AnswerLanguageSettings = lazy(() => import("./AnswerLanguageSettings"));
import { downloadAnswerPdf, downloadConversationPdf, downloadConversationsPdf } from "./pdfExport";
const LibraryPage = lazy(() => import("./LibraryPage"));
const SharedDocumentsPage = lazy(() => import("./SharedDocumentsPage"));
const DocumentReader = lazy(() => import("./DocumentReader"));
const OrganizationsPage = lazy(() => import("./OrganizationsPage"));
const DataProcessingPage = lazy(() => import("./DataProcessingPage"));
const BusinessToolsPage = lazy(() => import("./BusinessToolsPage"));
const SchoolToolsPage = lazy(() => import("./SchoolToolsPage"));
const AutomationSettings = lazy(() => import("./AutomationSettings"));
const LegalToolsPage = lazy(() => import("./LegalToolsPage"));
const LanguagePage = lazy(() => import("./LanguagePage"));
import type {
  AuthenticationResponse,
  ChatMessage,
  ChatRequestPayload,
  ChatResponse,
  DocumentListResponse,
  DocumentRecord,
  DocumentUploadResponse,
  KnowledgeBase,
  KnowledgeBaseListResponse,
  ConversationRecord,
  SavedChatMessage,
  SharedDocument,
  SharedReadingAnswer,
  UserProfile,
} from "./types";

type ItemAction = { label: string; icon: ReactNode; onClick: () => void; danger?: boolean };
type DeleteTarget =
  | { kind: "document"; knowledgeBaseId: string; document: DocumentRecord }
  | { kind: "folder"; knowledgeBase: KnowledgeBase };
type DeleteDialogState = {
  target: DeleteTarget;
  conversations: ConversationRecord[] | null;
  documentCount: number | null;
  loading: boolean;
  deleting: boolean;
  error: string;
};

const ADMIN_TAB_SESSION_KEY = "documind_admin_tab_session";
const IDLE_LOGOUT_MS = 15 * 60 * 1000;
const MEETING_NOTES_MAX_CHARS = 20_000;

function friendlyProcessingError(reason: string | null): string {
  const normalized = (reason ?? "").toLowerCase();
  if (normalized.includes("could not read text") || normalized.includes("no readable text")) {
    return "We could not read any text in this file. For a photo, make sure the writing is in focus, large enough, and well lit. You can also upload a text-based document.";
  }
  if (normalized.includes("too large") || normalized.includes("maximum") || normalized.includes("characters")) {
    return "This file is too large to process. Choose a smaller supported file.";
  }
  if (normalized.includes("cloudinary") || normalized.includes("storage is not configured")) {
    return "The file could not be saved. Document storage may need attention. Please try again later or contact support.";
  }
  if (normalized.includes("invalid pdf") || normalized.includes("pdf header") || normalized.includes("damaged")) {
    return "This file could not be opened. It may be damaged or password-protected. Try another supported file.";
  }
  return "We could not read or process this file. It may be damaged, protected, or unreadable. Try another supported file.";
}

function friendlyUploadError(error: unknown): string {
  const message = getErrorMessage(error);
  if (/\b413\b/.test(message)) {
    return "The upload service could not accept this file because it is too large. Choose a smaller supported file.";
  }
  if (/network error/i.test(message)) {
    return "Network error. Please check your connection and try again.";
  }
  if (/\b5\d\d\b|something went wrong on our end/i.test(message)) {
    return "Something went wrong while uploading this file. Please try again later.";
  }
  return message || "The upload could not be completed. Please try again.";
}

function sourceMatchDescription(label?: ChatMessage["confidence_label"], score?: number | null): string {
  if (label === "Strong match") return "Sources strongly match your question";
  if (label === "Partial match") return "Some sources match your question";
  if (label === "Weak match") return score === 0 ? "No matching passages found" : "Few sources match your question";
  if (label === "Document overview") return "Overview based on document sections";
  return "Source match unavailable";
}

function sidebarWidthLimit() {
  return Math.max(260, Math.min(420, Math.floor(window.innerWidth * 0.36)));
}

function ItemActionMenu({ label, open, onToggle, onClose, items }: {
  label: string;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  items: ItemAction[];
}) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [menuPosition, setMenuPosition] = useState({ top: 0, left: 0 });

  useEffect(() => {
    if (!open) return;
    function positionMenu() {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const menuHeight = items.length * 40 + 12;
      setMenuPosition({
        top: window.innerHeight - rect.bottom >= menuHeight ? rect.bottom + 4 : Math.max(8, rect.top - menuHeight - 4),
        left: Math.min(window.innerWidth - 188, Math.max(8, rect.right - 180)),
      });
    }
    positionMenu();
    window.addEventListener("resize", positionMenu);
    window.addEventListener("scroll", positionMenu, true);
    return () => {
      window.removeEventListener("resize", positionMenu);
      window.removeEventListener("scroll", positionMenu, true);
    };
  }, [open, items.length]);

  useEffect(() => {
    if (!open) return;
    function dismiss(event: PointerEvent) {
      const target = event.target;
      if (target instanceof Node && !triggerRef.current?.contains(target) && !menuRef.current?.contains(target)) onClose();
    }
    function closeOnEscape(event: KeyboardEvent) { if (event.key === "Escape") onClose(); }
    document.addEventListener("pointerdown", dismiss);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [open, onClose]);

  return (
    <div className="item-menu-wrap">
      <button ref={triggerRef} className="item-menu-trigger" type="button" aria-label={`More actions for ${label}`} aria-haspopup="menu" aria-expanded={open} title={`More actions for ${label}`} onClick={onToggle}>
        <MoreVertical size={17} />
      </button>
      {open && createPortal(
        <div ref={menuRef} className="item-menu" role="menu" aria-label={`Actions for ${label}`} style={{ top: menuPosition.top, left: menuPosition.left }}>
          {items.map((item) => (
            <button className={item.danger ? "danger-action" : ""} key={item.label} type="button" role="menuitem" onClick={() => { onClose(); item.onClick(); }}>
              {item.icon}<span>{item.label}</span>
            </button>
          ))}
        </div>, document.body,
      )}
    </div>
  );
}

/** The main application: sign in, manage documents, and chat with them. */
export default function App() {
  // Authentication form and saved session.
  const [token, setToken] = useState("");
  const [sessionChecking, setSessionChecking] = useState(true);
  const [consentRequired, setConsentRequired] = useState(false);
  const [consentLoaded, setConsentLoaded] = useState(false);
  const [consentVersions, setConsentVersions] = useState({terms_version:"", privacy_version:""});
  const [consentBusy, setConsentBusy] = useState(false);
  const [privacyExports,setPrivacyExports]=useState<{id:string;status:string;error:string|null;created_at:string;expires_at:string|null;download_url:string|null}[]>([]);
  const [privacyExportBusy,setPrivacyExportBusy]=useState(false);
  const [userProfile, setUserProfile] = useState<UserProfile | null>(null);
  const [activePage, setActivePage] = useState<"workspace" | "admin" | "billing" | "settings" | "upcoming" | "library" | "shared-documents" | "organizations" | "data-processing" | "tools" | "schools" | "legal" | "help" | "language">(() => window.location.pathname === "/help" ? "help" : window.location.pathname === "/language" ? "language" : "workspace");
  const [policyPath, setPolicyPath] = useState(() => window.location.pathname.startsWith('/policies') ? window.location.pathname : '');
  const [languageDocumentId, setLanguageDocumentId] = useState<string | undefined>();
  const help = useHelp();
  const [legalPage, setLegalPage] = useState<"terms" | "privacy" | null>(null);
  const [isRegistering, setIsRegistering] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [hasAcceptedTerms, setHasAcceptedTerms] = useState(false);
  const [adminBootstrapAvailable, setAdminBootstrapAvailable] = useState(false);
  const [adminBootstrapConfigured, setAdminBootstrapConfigured] = useState(false);
  const [adminAccountExists, setAdminAccountExists] = useState(false);
  const [adminBootstrapStatus, setAdminBootstrapStatus] = useState<"loading" | "ready" | "error">("loading");
  const [showAdminMenu, setShowAdminMenu] = useState(false);
  const [isAdminLogin, setIsAdminLogin] = useState(false);
  const [adminPasswordReset, setAdminPasswordReset] = useState(false);
  const [showAdminBootstrap, setShowAdminBootstrap] = useState(false);
  const [adminSetupCode, setAdminSetupCode] = useState("");

  useEffect(() => { help.setChatScreenOpen(!!token && activePage === "workspace"); }, [help.setChatScreenOpen, token, activePage]);

  useEffect(() => {
    const openMainChat = () => {
      setActivePage("workspace");
      window.setTimeout(() => questionInputRef.current?.focus(), 0);
    };
    window.addEventListener("documind:open-main-assistant", openMainChat);
    return () => window.removeEventListener("documind:open-main-assistant", openMainChat);
  }, []);

  useEffect(() => {
    const syncPath = () => { const path=window.location.pathname; setPolicyPath(path.startsWith('/policies')?path:''); setActivePage(path === "/help" ? "help" : path === "/language" ? "language" : "workspace"); };
    window.addEventListener("popstate", syncPath);
    return () => window.removeEventListener("popstate", syncPath);
  }, []);

  function openLanguageTool(documentId?: string) {
    setLanguageDocumentId(documentId);
    if (window.location.pathname !== "/language") window.history.pushState({}, "", "/language");
    setActivePage("language");
  }

  useEffect(() => {
    if (userProfile?.help_language === "en" || userProfile?.help_language === "sw") help.hydrateLanguage(userProfile.help_language);
  }, [userProfile?.help_language, help.hydrateLanguage]);

  useEffect(() => {
    const saveLanguage = (event: Event) => {
      if (!token) return;
      const language = (event as CustomEvent<"en" | "sw">).detail;
      void request("/auth/preferences", token, { method: "PUT", body: JSON.stringify({ help_language: language }) }).catch(() => undefined);
    };
    window.addEventListener("documind:help-language", saveLanguage);
    return () => window.removeEventListener("documind:help-language", saveLanguage);
  }, [token]);

  useEffect(() => {
    if (token) return;
    let cancelled = false;
    void request<{ available: boolean; configured: boolean; has_admin: boolean }>("/auth/admin/bootstrap/status", "")
      .then((status) => {
        if (cancelled) return;
        setAdminBootstrapAvailable(status.available);
        setAdminBootstrapConfigured(status.configured);
        setAdminAccountExists(status.has_admin);
        setAdminBootstrapStatus("ready");
      })
      .catch(() => {
        if (cancelled) return;
        setAdminBootstrapAvailable(false);
        setAdminBootstrapStatus("error");
      });
    return () => { cancelled = true; };
  }, [token]);

  // Knowledge bases and documents in the selected workspace.
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [organizations, setOrganizations] = useState<{ id: string; name: string; type: string; role: string }[]>([]);
  const [activeOrganizationId, setActiveOrganizationId] = useState("");
  const [billingOrganizationId, setBillingOrganizationId] = useState<string | null>(null);
  const [selectedKnowledgeBaseId, setSelectedKnowledgeBaseId] = useState("");
  const meetingNotesFolders = knowledgeBases.filter((folder) => !folder.is_archived && folder.can_upload === true);
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [expandedKnowledgeBaseIds, setExpandedKnowledgeBaseIds] = useState<Set<string>>(() => new Set());
  const [expandedDocumentIds, setExpandedDocumentIds] = useState<Set<string>>(() => new Set());
  const [folderDocuments, setFolderDocuments] = useState<Record<string, { items: DocumentRecord[]; loading: boolean; error: string }>>({});
  const [isUploadPanelOpen, setIsUploadPanelOpen] = useState(false);
  const [isImportantDatesOpen, setIsImportantDatesOpen] = useState(false);
  const [uploadLimitMb, setUploadLimitMb] = useState(10);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [isDesktopSidebarCollapsed, setIsDesktopSidebarCollapsed] = useState(() => localStorage.getItem("documind_sidebar_collapsed") === "true");
  const [sidebarWidth, setSidebarWidth] = useState(() => {
    const savedWidth = Number(localStorage.getItem("documind_sidebar_width"));
    const maxWidth = sidebarWidthLimit();
    return Number.isFinite(savedWidth) && savedWidth >= 240 ? Math.min(savedWidth, maxWidth) : Math.min(300, maxWidth);
  });
  const [openItemMenuId, setOpenItemMenuId] = useState<string | null>(null);
  const [isHelpPanelOpen, setIsHelpPanelOpen] = useState(false);
  const [isFinderOpen, setIsFinderOpen] = useState(false);
  const [initialFinderQuery, setInitialFinderQuery] = useState<string | null>(null);
  const [guideQuestion, setGuideQuestion] = useState("");
  const [guideAnswer, setGuideAnswer] = useState("");
  const [guideError, setGuideError] = useState("");
  const [guideBusy, setGuideBusy] = useState(false);
  const [newKnowledgeBaseName, setNewKnowledgeBaseName] = useState("");
  const [newKnowledgeBaseSensitive, setNewKnowledgeBaseSensitive] = useState(false);
  const [conversationHistory, setConversationHistory] = useState<ConversationRecord[]>([]);
  const [isHistoryLoading, setIsHistoryLoading] = useState(false);
  const [historyLoaded, setHistoryLoaded] = useState(false);

  useEffect(() => {
    localStorage.removeItem('documind_token');
    let cancelled = false;
    void request<UserProfile>("/auth/me")
      .then((profile) => {
        if (cancelled) return;
        // Admin authentication is scoped to the tab that signed in. A fresh
        // tab has no sessionStorage marker, so discard any restored cookie.
        if (profile.is_superuser && sessionStorage.getItem(ADMIN_TAB_SESSION_KEY) !== "active") {
          return request("/auth/logout", "", { method: "POST" })
            .catch(() => undefined)
            .then(() => { if (!cancelled) setActivePage("workspace"); });
        }
        setToken("cookie-session");
        setUserProfile(profile);
        setActivePage(window.location.pathname === "/language" ? "language" : window.location.pathname === "/help" ? "help" : profile.is_superuser ? "admin" : "workspace");
        return request<{required:boolean;terms_version:string;privacy_version:string}>("/privacy/consent/status")
          .then((status) => { if (!cancelled) { setConsentRequired(status.required); setConsentVersions(status); setConsentLoaded(true); } });
      })
      .catch(() => { if (!cancelled) setToken(""); })
      .finally(() => { if (!cancelled) setSessionChecking(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!token) return;
    let timeout = 0;
    const resetIdleTimer = () => {
      window.clearTimeout(timeout);
      timeout = window.setTimeout(() => { void handleLogout(); }, IDLE_LOGOUT_MS);
    };
    const activityEvents: (keyof WindowEventMap)[] = ["pointerdown", "keydown", "mousemove", "touchstart", "scroll"];
    activityEvents.forEach((event) => window.addEventListener(event, resetIdleTimer, { passive: true }));
    resetIdleTimer();
    return () => {
      window.clearTimeout(timeout);
      activityEvents.forEach((event) => window.removeEventListener(event, resetIdleTimer));
    };
  }, [token]);

  useEffect(()=>{
    if(!token || !consentLoaded || consentRequired || activePage !== 'settings')return;
    let cancelled=false;
    void request<{items:typeof privacyExports}>('/privacy/exports',token).then(result=>{if(!cancelled)setPrivacyExports(result.items);}).catch(()=>{});
    return()=>{cancelled=true;};
  },[token, consentLoaded, consentRequired, activePage]);

  // Chat messages and current conversation.
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [retryingMessageId, setRetryingMessageId] = useState<string | null>(null);
  const [isMeetingNotesOpen, setIsMeetingNotesOpen] = useState(false);
  const [meetingNotes, setMeetingNotes] = useState("");
  const [meetingNotesFolderId, setMeetingNotesFolderId] = useState("");
  const [isChoosingNotesFolder, setIsChoosingNotesFolder] = useState(false);
  const [isOrganizingNotes, setIsOrganizingNotes] = useState(false);
  const [isSavingMeetingNotes, setIsSavingMeetingNotes] = useState(false);
  const [meetingNotesOrganized, setMeetingNotesOrganized] = useState(false);
  const [meetingNotesError, setMeetingNotesError] = useState("");
  const [meetingNotesSavedMessage, setMeetingNotesSavedMessage] = useState("");
  const [activeReadingSession, setActiveReadingSession] = useState<{ id: string; documentId: string } | null>(null);
  const [sharingAnswerId, setSharingAnswerId] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [chatScope, setChatScope] = useState<"document" | "folder" | "library" | "folder_library" | "document_library">("folder");
  const [libraryCollectionId, setLibraryCollectionId] = useState<string | null>(null);
  const [libraryDocumentId, setLibraryDocumentId] = useState<string | null>(null);
  const [libraryDocumentTitle, setLibraryDocumentTitle] = useState("");
  const [sharedChatDocument, setSharedChatDocument] = useState<SharedDocument | null>(null);
  const [readingDocument, setReadingDocument] = useState<DocumentRecord | null>(null);
  const [conversationVisibility, setConversationVisibility] = useState<"private" | "shared">("private");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const questionInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (
      !activeReadingSession ||
      activePage !== "workspace" ||
      chatScope !== "document" ||
      selectedDocumentId !== activeReadingSession.documentId
    ) return;
    let stopped = false;
    let timer = 0;
    let afterId: string | null = null;
    let reportedFailure = false;
    const pollSharedAnswers = async () => {
      try {
        const query = afterId ? `?after_id=${encodeURIComponent(afterId)}` : "";
        const latest = await request<SharedReadingAnswer[]>(
          `/reading-sessions/${activeReadingSession.id}/shared-answers${query}`,
          token,
        );
        if (stopped) return;
        reportedFailure = false;
        if (latest.length > 0) {
          afterId = latest[latest.length - 1].id;
          setMessages((previous) => {
            const existing = new Set(previous.map((message) => message.shared_broadcast_id).filter(Boolean));
            const incoming = latest.filter((answer) => !existing.has(answer.id)).map((answer) => ({
              role: "assistant" as const,
              content: answer.answer,
              actor_name: answer.shared_by,
              shared_question: answer.question,
              shared_broadcast_id: answer.id,
              sources: answer.sources.map((source) => ({
                document_id: source.document_id ?? null,
                filename: source.filename,
                page_number: source.page_number ?? null,
                excerpt: source.excerpt ?? "",
                source_type: source.source_type,
                section_title: source.section_title,
              })),
            }));
            return incoming.length ? [...previous, ...incoming] : previous;
          });
        }
      } catch (pollError) {
        if (!stopped && !reportedFailure) {
          reportedFailure = true;
          setErrorMessage(getErrorMessage(pollError));
        }
      } finally {
        if (!stopped) timer = window.setTimeout(() => void pollSharedAnswers(), 1200);
      }
    };
    void pollSharedAnswers();
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [activePage, activeReadingSession, chatScope, selectedDocumentId, token]);

  // Shared feedback for network operations.
  const [isBusy, setIsBusy] = useState(false);
  const [busyMessage, setBusyMessage] = useState("Processing...");
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [uploadSuccess, setUploadSuccess] = useState("");
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const photoInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const [deleteDialog, setDeleteDialog] = useState<DeleteDialogState | null>(null);

  useEffect(() => { localStorage.setItem("documind_sidebar_width", String(sidebarWidth)); }, [sidebarWidth]);
  useEffect(() => { localStorage.setItem("documind_sidebar_collapsed", String(isDesktopSidebarCollapsed)); }, [isDesktopSidebarCollapsed]);
  useEffect(() => {
    const clampSidebar = () => setSidebarWidth((width) => Math.min(width, sidebarWidthLimit()));
    window.addEventListener("resize", clampSidebar);
    return () => window.removeEventListener("resize", clampSidebar);
  }, []);

  /** Load the current user's knowledge bases from the API. */
  async function refreshKnowledgeBases() {
    if (!token || !consentLoaded || consentRequired) return;

    try {
      const response = await request<KnowledgeBaseListResponse>(
        "/knowledge-bases",
        token
      );

      setKnowledgeBases(response.items);
      const visible = response.items.filter((knowledgeBase) => (knowledgeBase.organization_id ?? "") === activeOrganizationId);
      setSelectedKnowledgeBaseId((previousId) => {
        const previousStillExists = visible.some(
          (knowledgeBase) => knowledgeBase.id === previousId
        );
        return previousStillExists ? previousId : visible[0]?.id ?? "";
      });
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  async function refreshOrganizations() {
    if (!token) { setOrganizations([]); setActiveOrganizationId(""); return; }
    if (!consentLoaded || consentRequired) { setOrganizations([]); setActiveOrganizationId(""); return; }
    try {
      const result = await request<{ id: string; name: string; type: string; role: string }[]>("/organizations", token);
      setOrganizations(result);
      setActiveOrganizationId((current) => result.some((org) => org.id === current) ? current : "");
    } catch (error) { setErrorMessage(getErrorMessage(error)); }
  }

  async function recordOrganizationExport(resourceType: string, resourceId: string, knowledgeBaseId: string | null) {
    const folder = knowledgeBases.find((item) => item.id === knowledgeBaseId);
    if (folder?.organization_id) await request(`/organizations/${folder.organization_id}/exports`, token, { method: "POST", body: JSON.stringify({ resource_type: resourceType, resource_id: resourceId }) });
  }

  const inviteHandled = useRef(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const inviteToken = params.get("organization_invite");
    if (!inviteToken) { inviteHandled.current = false; return; }
    if (!token) { setSuccessMessage("You have an organization invitation. Sign in or create an account with the invited email to accept it."); return; }
    if (!consentLoaded || consentRequired) return;
    if (inviteHandled.current) return;
    inviteHandled.current = true;
    void request<{ organization_id: string; message: string }>(`/organizations/invites/${encodeURIComponent(inviteToken)}/accept`, token, { method: "POST" })
      .then((result) => { setSuccessMessage(result.message); setActiveOrganizationId(result.organization_id); setActivePage("workspace"); void refreshOrganizations(); window.history.replaceState({}, "", window.location.pathname); })
      .catch((error) => setErrorMessage(getErrorMessage(error)));
  }, [token, consentLoaded, consentRequired]);

  /** Load saved conversations for the history panel. */
  async function refreshConversationHistory() {
    if (!token || !consentLoaded || consentRequired) {
      setConversationHistory([]);
      setHistoryLoaded(false);
      return;
    }
    setIsHistoryLoading(true);
    try {
      const history = await request<ConversationRecord[]>("/conversations", token);
      setConversationHistory(history);
      setHistoryLoaded(true);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsHistoryLoading(false);
    }
  }

  /** Load documents belonging to the currently selected knowledge base. */
  async function refreshDocuments() {
    if (!token || !consentLoaded || consentRequired || !selectedKnowledgeBaseId) {
      setDocuments([]);
      return;
    }

    setDocuments([]);
    setFolderDocuments((previous) => ({
      ...previous,
      [selectedKnowledgeBaseId]: { items: previous[selectedKnowledgeBaseId]?.items ?? [], loading: true, error: "" },
    }));
    try {
      const response = await request<DocumentListResponse>(
        `/knowledge-bases/${selectedKnowledgeBaseId}/documents`,
        token
      );
      setDocuments(response.items);
      setFolderDocuments((previous) => ({
        ...previous,
        [selectedKnowledgeBaseId]: { items: response.items, loading: false, error: "" },
      }));
    } catch (error) {
      setFolderDocuments((previous) => ({
        ...previous,
        [selectedKnowledgeBaseId]: { items: previous[selectedKnowledgeBaseId]?.items ?? [], loading: false, error: getErrorMessage(error) },
      }));
      setErrorMessage(getErrorMessage(error));
    }
  }

  /** Expand a folder and load its document names for the sidebar tree. */
  async function toggleKnowledgeBase(knowledgeBaseId: string) {
    const isExpanded = expandedKnowledgeBaseIds.has(knowledgeBaseId);
    setExpandedKnowledgeBaseIds((previous) => {
      const next = new Set(previous);
      if (next.has(knowledgeBaseId)) next.delete(knowledgeBaseId);
      else next.add(knowledgeBaseId);
      return next;
    });
    if (isExpanded) return;

    // Chat history is only needed after opening a folder. Keep the initial
    // workspace render independent of this larger, optional request.
    if (!historyLoaded && !isHistoryLoading) void refreshConversationHistory();

    setFolderDocuments((previous) => ({
      ...previous,
      [knowledgeBaseId]: { items: previous[knowledgeBaseId]?.items ?? [], loading: true, error: "" },
    }));
    try {
      const response = await request<DocumentListResponse>(
        `/knowledge-bases/${knowledgeBaseId}/documents`,
        token
      );
      setFolderDocuments((previous) => ({
        ...previous,
        [knowledgeBaseId]: { items: response.items, loading: false, error: "" },
      }));
      if (knowledgeBaseId === selectedKnowledgeBaseId) setDocuments(response.items);
    } catch (error) {
      setFolderDocuments((previous) => ({
        ...previous,
        [knowledgeBaseId]: {
          items: previous[knowledgeBaseId]?.items ?? [],
          loading: false,
          error: getErrorMessage(error),
        },
      }));
    }
  }

  // Refresh data after login or when the selected knowledge base changes.
  useEffect(() => {
    void refreshKnowledgeBases();
    setConversationHistory([]);
    setHistoryLoaded(false);
  }, [token, activeOrganizationId, consentLoaded, consentRequired]);

  useEffect(() => { void refreshOrganizations(); }, [token, consentLoaded, consentRequired]);

  useEffect(() => {
    void refreshDocuments();
    setMessages([]);
    setConversationId(null);
  }, [token, selectedKnowledgeBaseId, consentLoaded, consentRequired]);

  async function openUploadPanel() {
    setUploadError("");
    setUploadSuccess("");
    setIsUploadPanelOpen(true);
    if (!selectedKnowledgeBaseId) return;
    try {
      const config = await request<{ max_upload_mb: number }>(`/knowledge-bases/${selectedKnowledgeBaseId}/documents/upload-config`, token);
      setUploadLimitMb(config.max_upload_mb);
    } catch (error) {
      setUploadError(getErrorMessage(error));
    }
  }

  // Uploads are indexed in the background; poll until the saved status changes.
  const hasProcessingDocuments = documents.some(
    (document) => document.status === "pending" || document.status === "processing"
  );
  useEffect(() => {
    if (!token || !consentLoaded || consentRequired || !selectedKnowledgeBaseId || !hasProcessingDocuments) return;
    let cancelled = false;
    let timer = 0;
    const poll = (delay: number) => {
      timer = window.setTimeout(async () => {
        if (cancelled) return;
        let nextDelay = 5_000;
        try {
          const response = await request<DocumentListResponse>(
            `/knowledge-bases/${selectedKnowledgeBaseId}/documents`, token
          );
          if (cancelled) return;
          setDocuments(response.items);
          setFolderDocuments((previous) => ({
            ...previous,
            [selectedKnowledgeBaseId]: { items: response.items, loading: false, error: "" },
          }));
          if (!response.items.some((document) => document.status === "pending" || document.status === "processing")) return;
        } catch {
          // Keep the last known statuses; use a longer delay while the API recovers.
          nextDelay = 10_000;
        }
        if (!cancelled) poll(nextDelay);
      }, delay);
    };
    poll(5_000);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [token, selectedKnowledgeBaseId, hasProcessingDocuments, consentLoaded, consentRequired]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isBusy]);

  useEffect(() => {
    if (!isMobileSidebarOpen && !isHelpPanelOpen) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setIsMobileSidebarOpen(false);
        setIsHelpPanelOpen(false);
      }
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [isMobileSidebarOpen, isHelpPanelOpen]);

  useEffect(() => {
    if (!deleteDialog || deleteDialog.deleting) return;
    function cancelOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setDeleteDialog(null);
    }
    window.addEventListener("keydown", cancelOnEscape);
    return () => window.removeEventListener("keydown", cancelOnEscape);
  }, [deleteDialog]);

  /** Register a new user or sign in an existing user. */
  async function handleAuthentication(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage("");
    setSuccessMessage("");
    if ((isRegistering && !fullName.trim()) || !email.trim() || !password || (isRegistering && !confirmPassword)) {
      setErrorMessage(isRegistering ? "Please fill in all fields." : "Please enter both email and password.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setErrorMessage("Please enter a valid email address.");
      return;
    }
    if (isRegistering && password !== confirmPassword) {
      setErrorMessage("Passwords do not match. Please check and try again.");
      return;
    }
    if (isRegistering && password.length < 8) {
      setErrorMessage("Password must be at least 8 characters long.");
      return;
    }
    if (isRegistering && !hasAcceptedTerms) {
      setErrorMessage("Accept the Terms of Service and Privacy Notice to create your account.");
      return;
    }
    setIsBusy(true);
    setBusyMessage(isRegistering ? "Creating your account..." : "Signing you in...");
    setErrorMessage("");

    try {
      const endpoint = isRegistering ? "/auth/register" : "/auth/login";
      const credentials = isRegistering
        ? { full_name: fullName.trim(), email: email.trim(), password, accept_terms: hasAcceptedTerms }
        : { email: email.trim(), password, admin_login: isAdminLogin };

      const response = await request<AuthenticationResponse>(endpoint, "", {
        method: "POST",
        body: JSON.stringify(credentials),
      });

      if (isRegistering) {
        setIsRegistering(false);
        setPassword("");
        setConfirmPassword("");
        setHasAcceptedTerms(false);
        setSuccessMessage("Account created successfully!");
        return;
      }
      if (isAdminLogin && !response.user.is_superuser) {
        setErrorMessage("This account does not have administrator access. Sign in with an administrator account.");
        setPassword("");
        return;
      }
      setToken("cookie-session");
      setUserProfile(response.user);
      if (response.user.is_superuser) sessionStorage.setItem(ADMIN_TAB_SESSION_KEY, "active");
      setActivePage(response.user.is_superuser ? "admin" : "workspace");
      setPassword("");
      const consent = await request<{required:boolean;terms_version:string;privacy_version:string}>("/privacy/consent/status");
      setConsentRequired(consent.required); setConsentVersions(consent);
      setConsentLoaded(true);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleAdminPasswordReset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password.length < 8) { setErrorMessage("Password must be at least 8 characters long."); return; }
    if (password !== confirmPassword) { setErrorMessage("Passwords do not match. Please check and try again."); return; }
    if (totpCode.length !== 6) { setErrorMessage("Enter the six-digit recovery authenticator code."); return; }
    setIsBusy(true); setBusyMessage("Resetting administrator password..."); setErrorMessage(""); setSuccessMessage("");
    try {
      const result = await request<{message:string}>("/auth/admin/password-reset", "", {method:"POST",body:JSON.stringify({email:email.trim(),code:totpCode,new_password:password})});
      setAdminPasswordReset(false); setPassword(""); setConfirmPassword(""); setTotpCode(""); setSuccessMessage(result.message);
    } catch (error) { setErrorMessage(getErrorMessage(error)); }
    finally { setIsBusy(false); }
  }

  async function handleAdminBootstrap(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!hasAcceptedTerms) {
      setErrorMessage("Accept the Terms of Service and Privacy Notice to create an account.");
      return;
    }
    setIsBusy(true);
    setBusyMessage("Creating the first administrator...");
    setErrorMessage("");
    try {
      const response = await request<AuthenticationResponse>("/auth/admin/bootstrap", "", {
        method: "POST",
        body: JSON.stringify({ full_name: fullName, email, password, setup_code: adminSetupCode, accept_terms: hasAcceptedTerms }),
      });
      setAdminBootstrapAvailable(false);
      setToken("cookie-session");
      setUserProfile(response.user);
      if (response.user.is_superuser) sessionStorage.setItem(ADMIN_TAB_SESSION_KEY, "active");
      setActivePage("admin");
      setPassword("");
      setAdminSetupCode("");
      setConsentRequired(false);
      setConsentLoaded(true);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsBusy(false);
    }
  }

  async function handleGoogleSignIn(credential: string, mode: "login" | "register", acceptedTerms: boolean) {
    if (mode === "register" && !acceptedTerms) {
      setErrorMessage("Accept the Terms of Service and Privacy Notice before creating your account.");
      return;
    }
    setIsBusy(true);
    setBusyMessage(mode === "register" ? "Creating your account with Google..." : "Signing you in with Google...");
    setErrorMessage("");
    try {
      const response = await request<AuthenticationResponse>("/auth/google", "", {
        method: "POST",
        body: JSON.stringify({ credential, mode, accept_terms: acceptedTerms }),
      });
      setToken("cookie-session");
      setUserProfile(response.user);
      if (response.user.is_superuser) sessionStorage.setItem(ADMIN_TAB_SESSION_KEY, "active");
      setActivePage(response.user.is_superuser ? "admin" : "workspace");
      setPassword("");
      const consent = await request<{required:boolean;terms_version:string;privacy_version:string}>("/privacy/consent/status");
      setConsentRequired(consent.required); setConsentVersions(consent);
      setConsentLoaded(true);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsBusy(false);
    }
  }

  /** Clear all user-specific data when signing out. */
  async function handleLogout() {
    try { await request("/auth/logout", token, {method:"POST"}); } catch { /* Clear local state even if the server is unreachable. */ }
    setToken("");
    sessionStorage.removeItem(ADMIN_TAB_SESSION_KEY);
    setConsentRequired(false);
    setConsentLoaded(false);
    setKnowledgeBases([]);
    setSelectedKnowledgeBaseId("");
    setSelectedDocumentId("");
    setDocuments([]);
    setExpandedKnowledgeBaseIds(new Set());
    setFolderDocuments({});
    setMessages([]);
    setConversationId(null);
    setConversationHistory([]);
    setIsMobileSidebarOpen(false);
    setUserProfile(null);
    setActivePage("workspace");
    setLegalPage(null);
    setErrorMessage("");
  }

  async function acceptCurrentNotices() {
    setConsentBusy(true); setErrorMessage("");
    try {
      await request('/privacy/consent', token, {method:'POST', body:JSON.stringify({accept_terms:true,accept_privacy:true})});
      setConsentRequired(false); setSuccessMessage('Current Terms and Privacy Notice accepted.');
    } catch (error) { setErrorMessage(getErrorMessage(error)); }
    finally { setConsentBusy(false); }
  }

  async function refreshPrivacyExports(){
    const result=await request<{items:typeof privacyExports}>('/privacy/exports',token);
    setPrivacyExports(result.items);
  }
  async function requestPersonalExport(){
    setPrivacyExportBusy(true);setErrorMessage('');setSuccessMessage('');
    try{const created=await request<{id:string;message:string}>('/privacy/exports',token,{method:'POST'});setSuccessMessage(created.message);await refreshPrivacyExports();}
    catch(error){setErrorMessage(getErrorMessage(error));}finally{setPrivacyExportBusy(false);}
  }
  async function requestAccountDeletion(){
    const confirmation=window.prompt('This asks us to delete your account, folders, files, chats, reminders, and linked WhatsApp account. Some records may need to stay for safety or legal reasons. Type DELETE MY ACCOUNT to continue.');
    if(confirmation!=='DELETE MY ACCOUNT')return;
    try{await request('/privacy/account',token,{method:'DELETE',body:JSON.stringify({confirmation})});setSuccessMessage('Your account deletion request was received. Cleanup will run shortly.');await request('/auth/logout',token,{method:'POST'});setToken('');setUserProfile(null);}
    catch(error){setErrorMessage(getErrorMessage(error));}
  }

  function openLegalPage(page: "terms" | "privacy") {
    setLegalPage(page);
    setIsMobileSidebarOpen(false);
  }

  /** Start an empty conversation while keeping the selected folder and file. */
  function handleNewChat() {
    if (isBusy) return;
    setConversationId(null);
    setMessages([]);
    setQuestion("");
    setErrorMessage("");
    setIsHelpPanelOpen(false);
    setIsMobileSidebarOpen(false);
    window.setTimeout(() => questionInputRef.current?.focus(), 0);
  }

  /** Reopen a saved conversation, including the source excerpts for each answer. */
  async function handleOpenConversation(conversation: ConversationRecord) {
    if (isBusy) return;
    setIsBusy(true);
    setBusyMessage("Opening saved conversation...");
    setErrorMessage("");
    try {
      const sharedDocument = conversation.document_id
        ? (await request<SharedDocument[]>("/documents/shared", token)).find((item) => item.document_id === conversation.document_id)
        : undefined;
      if (sharedDocument) {
        setSelectedKnowledgeBaseId("");
        setSharedChatDocument(sharedDocument);
      } else {
        if (conversation.knowledge_base_id) setSelectedKnowledgeBaseId(conversation.knowledge_base_id);
        setSharedChatDocument(null);
      }
      setSelectedDocumentId(conversation.document_id ?? "");
      setChatScope(conversation.scope_type ?? (conversation.document_id ? "document" : "folder"));
      setLibraryCollectionId(conversation.library_collection_id ?? null);
      setLibraryDocumentId(conversation.library_document_id ?? null);
      setLibraryDocumentTitle("");
      setConversationVisibility(conversation.visibility ?? "private");
      if (conversation.document_id && conversation.knowledge_base_id) {
        setExpandedKnowledgeBaseIds((previous) => new Set(previous).add(conversation.knowledge_base_id!));
        setExpandedDocumentIds((previous) => new Set(previous).add(conversation.document_id!));
      }
      const saved = await request<SavedChatMessage[]>(
        `/conversations/${conversation.id}/messages`,
        token,
      );
      setMessages(saved.map(({ id, role, content, sources, actor_name, metadata, feedback_status }) => ({
        message_id: id,
        role: role === "assistant" ? "assistant" : "user",
        content,
        sources,
        actor_name,
        confidence_label: metadata?.confidence_label,
        confidence_score: metadata?.confidence_score,
        answer_language: metadata?.answer_language,
        feedback_status,
      })));
      setConversationId(conversation.id);
      setIsMobileSidebarOpen(false);
      if (conversation.knowledge_base_id && !sharedDocument) await recordOrganizationExport("conversation", conversation.id, conversation.knowledge_base_id);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsBusy(false);
    }
  }

  function openFoundFile(hit: FileSearchHit) {
    if (!hit.file_id || !hit.folder_id) return;
    clearCurrentConversation();
    setActivePage("workspace");
    setActiveOrganizationId(hit.organization_id ?? "");
    setSelectedKnowledgeBaseId(hit.folder_id);
    setSelectedDocumentId(hit.file_id);
    setChatScope("document");
    setExpandedKnowledgeBaseIds((previous) => new Set(previous).add(hit.folder_id!));
    setExpandedDocumentIds((previous) => new Set(previous).add(hit.file_id!));
    setIsFinderOpen(false);
    setInitialFinderQuery(null);
  }

  function openFoundPublicDocument(hit: FileSearchHit) {
    if (!hit.collection_id) return;
    clearCurrentConversation();
    setActivePage("workspace");
    setActiveOrganizationId("");
    setSelectedKnowledgeBaseId("");
    setSelectedDocumentId("");
    setLibraryCollectionId(hit.collection_id);
    setLibraryDocumentId(null);
    setLibraryDocumentTitle("");
    setSharedChatDocument(null);
    setChatScope("library");
    setIsFinderOpen(false);
    setInitialFinderQuery(null);
  }

  function openFoundChat(hit: ChatSearchHit) {
    const conversation: ConversationRecord = {
      id: hit.id,
      title: hit.title,
      knowledge_base_id: hit.folder_id,
      document_id: hit.document_id,
      scope_type: hit.scope_type,
      library_collection_id: hit.library_collection_id ?? null,
      library_document_id: hit.library_document_id ?? null,
      visibility: hit.visibility,
      created_at: hit.created_at,
      is_archived: hit.is_archived,
      is_pinned: false,
    };
    setActivePage("workspace");
    setActiveOrganizationId(hit.organization_id ?? "");
    setIsFinderOpen(false);
    setInitialFinderQuery(null);
    void handleOpenConversation(conversation);
  }

  function closeFinder() {
    setIsFinderOpen(false);
    setInitialFinderQuery(null);
  }

  /** Download a history item without first navigating into it. */
  async function handleDownloadConversation(conversation: ConversationRecord) {
    try {
      const saved = await request<SavedChatMessage[]>(
        `/conversations/${conversation.id}/messages`,
        token,
      );
      if (conversation.knowledge_base_id) await recordOrganizationExport("conversation", conversation.id, conversation.knowledge_base_id);
      await downloadConversationPdf(conversation.title, saved);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  async function changeConversationVisibility(next: "private" | "shared") {
    if (conversationId) {
      try {
        const result = await request<ConversationRecord>(`/conversations/${conversationId}`, token, {
          method: "PATCH",
          body: JSON.stringify({ visibility: next }),
        });
        setConversationVisibility(result.visibility ?? next);
        await refreshConversationHistory();
      } catch (error) { setErrorMessage(getErrorMessage(error)); }
      return;
    }
    setConversationVisibility(next);
  }

  function chooseExamplePrompt(prompt: string) {
    setQuestion(prompt);
    setIsHelpPanelOpen(false);
    window.setTimeout(() => questionInputRef.current?.focus(), 0);
  }

  async function askGuideQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (guideQuestion.trim().length < 2 || guideBusy) return;
    setGuideBusy(true); setGuideError(""); setGuideAnswer("");
    try {
      const result = await request<{ answer: string }>("/help/ask", token, {
        method: "POST", body: JSON.stringify({ question: guideQuestion.trim() }),
      });
      setGuideAnswer(result.answer);
    } catch (error) { setGuideError(getErrorMessage(error)); }
    finally { setGuideBusy(false); }
  }

  function clearCurrentConversation() {
    setConversationId(null);
    setMessages([]);
    setQuestion("");
    setActiveReadingSession(null);
    setSharingAnswerId(null);
  }

  function handleSelectKnowledgeBase(knowledgeBaseId: string) {
    if (knowledgeBaseId !== selectedKnowledgeBaseId || selectedDocumentId || chatScope !== "folder") {
      clearCurrentConversation();
    }
    setSelectedKnowledgeBaseId(knowledgeBaseId);
    setSelectedDocumentId("");
    setSharedChatDocument(null);
    setChatScope("folder");
    setIsMobileSidebarOpen(false);
  }

  function handleSelectDocument(knowledgeBaseId: string, documentId: string): boolean {
    if (["folder", "folder_library"].includes(chatScope) && selectedKnowledgeBaseId) {
      const folderName = knowledgeBases.find((folder) => folder.id === selectedKnowledgeBaseId)?.name ?? "this folder";
      const confirmed = window.confirm(`Switch to This document? Your current chat across ${folderName} will remain saved in the folder's chat history.`);
      if (!confirmed) return false;
    }
    if (knowledgeBaseId !== selectedKnowledgeBaseId || documentId !== selectedDocumentId || chatScope !== "document") {
      clearCurrentConversation();
    }
    setSelectedKnowledgeBaseId(knowledgeBaseId);
    setSelectedDocumentId(documentId);
    setSharedChatDocument(null);
    setChatScope("document");
    setExpandedKnowledgeBaseIds((previous) => new Set(previous).add(knowledgeBaseId));
    setExpandedDocumentIds((previous) => new Set(previous).add(documentId));
    setIsMobileSidebarOpen(false);
    return true;
  }

  function openLibraryDocumentAI(document: { id: string; collection_id: string; title: string }) {
    clearCurrentConversation();
    setActiveOrganizationId("");
    setSelectedKnowledgeBaseId("");
    setSelectedDocumentId("");
    setSharedChatDocument(null);
    setLibraryCollectionId(document.collection_id);
    setLibraryDocumentId(document.id);
    setLibraryDocumentTitle(document.title);
    setChatScope("library");
    setActivePage("workspace");
  }

  function openSharedDocumentAI(document: SharedDocument, readingSessionId?: string) {
    clearCurrentConversation();
    setActiveOrganizationId("");
    setSelectedKnowledgeBaseId("");
    setSelectedDocumentId(document.document_id);
    setSharedChatDocument(document);
    setLibraryCollectionId(null);
    setLibraryDocumentId(null);
    setLibraryDocumentTitle("");
    setChatScope("document");
    setActiveReadingSession(readingSessionId ? { id: readingSessionId, documentId: document.document_id } : null);
    setActivePage("workspace");
  }

  async function compareWithConstitution(documentId: string, sharedDocument?: SharedDocument) {
    setErrorMessage("");
    try {
      const collections = await request<{ id: string; slug: string; name: string; ready_document_count: number }[]>("/library/collections", token);
      const constitution = collections.find((collection) => collection.slug === "constitution" || /constitution/i.test(collection.name));
      if (!constitution || constitution.ready_document_count === 0) {
        setErrorMessage("The Kenyan Constitution collection is not available yet. Ask an administrator to add the official source before comparing.");
        return;
      }
      clearCurrentConversation();
      setSelectedDocumentId(documentId);
      const listedDocument = documents.find((document) => document.id === documentId && document.shared);
      setSharedChatDocument(sharedDocument ?? (listedDocument ? {
        ...listedDocument,
        document_id: listedDocument.id,
        filename: listedDocument.original_filename,
        content_type: "",
        owner_name: null,
        owner_email: null,
        recipient_name: null,
        recipient_email: null,
        share_status: "accepted",
        can_control_reading: false,
        recipient_knowledge_base_id: listedDocument.knowledge_base_id ?? null,
      } : null));
      setLibraryCollectionId(constitution.id);
      setLibraryDocumentId(null);
      setLibraryDocumentTitle("");
      setChatScope("document_library");
      setActivePage("workspace");
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  function toggleDocumentHistory(documentId: string) {
    setExpandedDocumentIds((previous) => {
      const next = new Set(previous);
      if (next.has(documentId)) next.delete(documentId);
      else next.add(documentId);
      return next;
    });
  }

  /** Create a private knowledge base for the current user. */
  async function handleCreateKnowledgeBase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newKnowledgeBaseName.trim()) return;

    setIsBusy(true);
    setBusyMessage("Preparing your knowledge base...");
    setErrorMessage("");

    try {
      const created = await request<KnowledgeBase>("/knowledge-bases", token, {
        method: "POST",
        body: JSON.stringify({ name: newKnowledgeBaseName.trim(), organization_id: activeOrganizationId || null, is_sensitive:newKnowledgeBaseSensitive }),
      });

      setNewKnowledgeBaseName("");
      setNewKnowledgeBaseSensitive(false);
      await refreshKnowledgeBases();
      setSelectedKnowledgeBaseId(created.id);
      setSelectedDocumentId("");
      setExpandedKnowledgeBaseIds((previous) => new Set(previous).add(created.id));
      setFolderDocuments((previous) => ({
        ...previous,
        [created.id]: { items: [], loading: false, error: "" },
      }));
      setIsMobileSidebarOpen(false);
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsBusy(false);
    }
  }

  /** Upload up to ten files directly to storage with a small bounded worker pool. */
  async function handleUpload(event: ChangeEvent<HTMLInputElement>) {
    const selectedFiles = Array.from(event.target.files ?? []);
    if (!selectedFiles.length || !selectedKnowledgeBaseId) return;

    if (selectedFiles.length > 10) {
      setUploadError("Choose up to 10 files per upload.");
      event.target.value = "";
      return;
    }

    setIsBusy(true);
    setBusyMessage(`Preparing secure upload for ${selectedFiles.length} file${selectedFiles.length === 1 ? "" : "s"}…`);
    setUploadError("");
    setUploadSuccess("");
    setUploadProgress(0);
    const acceptedType = /\.(pdf|txt|md|csv|json|html|docx|pptx|xlsx|jpe?g|png|heic)$/i;
    const validationFailures: string[] = [];
    const files = selectedFiles.filter((file) => {
      if (!acceptedType.test(file.name)) {
        validationFailures.push(`${file.name}: Unsupported file type. Choose PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG, PNG, or HEIC.`);
        return false;
      }
      if (file.size > uploadLimitMb * 1_000_000) {
        validationFailures.push(`${file.name}: The maximum file size is ${uploadLimitMb} MB.`);
        return false;
      }
      return true;
    });
    let uploaded = 0;
    const failures: string[] = [];
    try {
      if (files.length) {
        const prepared = await request<{ uploads: CloudinaryUploadSession[] }>(
          `/knowledge-bases/${selectedKnowledgeBaseId}/documents/upload-sessions`, token,
          { method: "POST", body: JSON.stringify({ files: files.map((file) => ({ filename: file.name, size_bytes: file.size })) }) },
        );
        const loaded = files.map(() => 0);
        const totalBytes = Math.max(1, files.reduce((sum, file) => sum + file.size, 0));
        let lastPercent = -1;
        let nextIndex = 0;
        let completed = 0;
        const worker = async () => {
          while (nextIndex < files.length) {
            const index = nextIndex++;
            const file = files[index];
            const session = prepared.uploads[index];
            try {
              setBusyMessage(`Uploading ${completed + 1} of ${files.length}: ${file.name}`);
              await uploadToCloudinary(file, session, (bytesLoaded) => {
                loaded[index] = bytesLoaded;
                const percent = Math.min(99, Math.floor(loaded.reduce((sum, value) => sum + value, 0) * 100 / totalBytes));
                if (percent !== lastPercent) { lastPercent = percent; setUploadProgress(percent); }
              });
              const completionPath = `/knowledge-bases/${selectedKnowledgeBaseId}/documents/upload-sessions/${session.document_id}/complete`;
              let completionError: unknown;
              for (let attempt = 0; attempt < 3; attempt += 1) {
                try {
                  await request<DocumentUploadResponse>(completionPath, token, { method: "POST" });
                  completionError = undefined;
                  break;
                } catch (error) {
                  completionError = error;
                  if (attempt < 2) await new Promise((resolve) => window.setTimeout(resolve, 800 * (attempt + 1)));
                }
              }
              if (completionError) throw completionError;
              uploaded += 1;
            } catch (error) {
              failures.push(`${file.name}: ${friendlyUploadError(error)}`);
              // Keep the reserved record if completion could not be confirmed.
              // The session expiry job will clean it and its stored asset later.
            } finally {
              completed += 1;
              loaded[index] = file.size;
              const percent = Math.floor(loaded.reduce((sum, value) => sum + value, 0) * 100 / totalBytes);
              setUploadProgress(percent);
              setBusyMessage(`${completed} of ${files.length} file${files.length === 1 ? "" : "s"} sent. Preparing them in the background…`);
            }
          }
        };
        await Promise.all(Array.from({ length: Math.min(3, files.length) }, () => worker()));
      }
      await refreshDocuments();
      if (failures.length || validationFailures.length) {
        const allFailures = [...validationFailures, ...failures];
        const shownFailures = allFailures.slice(0, 3).join("; ");
        const remaining = allFailures.length > 3 ? `; and ${allFailures.length - 3} more` : "";
        setUploadError(uploaded ? `${uploaded} of ${selectedFiles.length} files uploaded. ${shownFailures}${remaining}` : `${shownFailures}${remaining}`);
      } else if (uploaded) {
        setUploadSuccess(`${uploaded} file${uploaded === 1 ? " was" : "s were"} uploaded. Your files are being prepared. You can keep using the app.`);
      }
    } catch (error) {
      setUploadError(friendlyUploadError(error));
    } finally {
      setIsBusy(false);
      window.setTimeout(() => setUploadProgress(null), 700);
      event.target.value = "";
    }
  }

  function deleteTargetKey(target: DeleteTarget) {
    return target.kind === "document" ? `document:${target.document.id}` : `folder:${target.knowledgeBase.id}`;
  }

  /** Fetch the current history before showing any destructive action. */
  async function openDeleteConfirmation(target: DeleteTarget, retry = false) {
    if (deleteDialog && !retry) return;
    if (isBusy) {
      const message = "Please wait for the current action to finish before deleting a file or folder.";
      if (isUploadPanelOpen) setUploadError(message);
      else setErrorMessage(message);
      return;
    }
    const targetKey = deleteTargetKey(target);
    setDeleteDialog({ target, conversations: null, documentCount: null, loading: true, deleting: false, error: "" });
    try {
      const savedConversations = await request<ConversationRecord[]>("/conversations", token);
      let conversations: ConversationRecord[];
      let documentCount: number | null = null;
      if (target.kind === "document") {
        conversations = savedConversations.filter((conversation) => conversation.document_id === target.document.id);
      } else {
        const listing = await request<DocumentListResponse>(`/knowledge-bases/${target.knowledgeBase.id}/documents`, token);
        conversations = savedConversations.filter((conversation) => conversation.knowledge_base_id === target.knowledgeBase.id);
        documentCount = listing.total;
      }
      setDeleteDialog((current) => current && deleteTargetKey(current.target) === targetKey
        ? { ...current, conversations, documentCount, loading: false }
        : current);
    } catch (error) {
      setDeleteDialog((current) => current && deleteTargetKey(current.target) === targetKey
        ? { ...current, loading: false, error: getErrorMessage(error) }
        : current);
    }
  }

  function handleDeleteDocument(knowledgeBaseId: string, document: DocumentRecord) {
    void openDeleteConfirmation({ kind: "document", knowledgeBaseId, document });
  }

  async function confirmDeleteWithHistory(downloadHistory: boolean) {
    const pending = deleteDialog;
    if (!pending || pending.loading || pending.deleting || pending.error || !pending.conversations) return;
    const targetKey = deleteTargetKey(pending.target);
    setDeleteDialog({ ...pending, deleting: true, error: "" });
    let historyDownloaded = false;
    try {
      if (downloadHistory && pending.conversations.length) {
        const conversationsWithMessages = await Promise.all(pending.conversations.map(async (conversation) => {
          const messages = await request<SavedChatMessage[]>(`/conversations/${conversation.id}/messages`, token);
          if (conversation.knowledge_base_id) await recordOrganizationExport("conversation", conversation.id, conversation.knowledge_base_id);
          return { title: conversation.title || "Saved conversation", messages };
        }));
        const title = pending.target.kind === "document"
          ? pending.target.document.original_filename
          : pending.target.knowledgeBase.name;
        await downloadConversationsPdf(title, conversationsWithMessages);
        historyDownloaded = true;
      }

      if (pending.target.kind === "document") {
        await request<void>(
          `/knowledge-bases/${pending.target.knowledgeBaseId}/documents/${pending.target.document.id}`,
          token,
          { method: "DELETE" },
        );
      } else {
        await request<void>(`/knowledge-bases/${pending.target.knowledgeBase.id}`, token, { method: "DELETE" });
      }

      setDeleteDialog(null);
      if (pending.target.kind === "document") {
        const knowledgeBaseId = pending.target.knowledgeBaseId;
        if (selectedDocumentId === pending.target.document.id) {
          setSelectedDocumentId(""); setConversationId(null); setMessages([]);
        }
        void refreshDocuments();
        void refreshConversationHistory();
        try {
          const refreshed = await request<DocumentListResponse>(`/knowledge-bases/${knowledgeBaseId}/documents`, token);
          setFolderDocuments((previous) => ({ ...previous, [knowledgeBaseId]: { items: refreshed.items, loading: false, error: "" } }));
        } catch (error) {
          setErrorMessage(getErrorMessage(error));
        }
      } else {
        const folderId = pending.target.knowledgeBase.id;
        if (selectedKnowledgeBaseId === folderId) {
          setSelectedKnowledgeBaseId(""); setSelectedDocumentId(""); setConversationId(null); setMessages([]);
        }
        setFolderDocuments((previous) => {
          const next = { ...previous };
          delete next[folderId];
          return next;
        });
        void Promise.all([refreshKnowledgeBases(), refreshConversationHistory()]);
      }
    } catch (error) {
      const message = historyDownloaded
        ? `The PDF was downloaded, but the item could not be deleted. Your files and chats are still saved. ${getErrorMessage(error)}`
        : getErrorMessage(error);
      setDeleteDialog((current) => current && deleteTargetKey(current.target) === targetKey
        ? { ...current, deleting: false, error: message }
        : current);
    }
  }

  async function updateItem(path: string, data: Record<string, string | boolean>) {
    try {
      await request(path, token, { method: "PATCH", body: JSON.stringify(data) });
      await Promise.all([refreshKnowledgeBases(), refreshDocuments(), refreshConversationHistory()]);
      await Promise.all(Array.from(expandedKnowledgeBaseIds).map(async (knowledgeBaseId) => {
        const refreshed = await request<DocumentListResponse>(`/knowledge-bases/${knowledgeBaseId}/documents`, token);
        setFolderDocuments((previous) => ({ ...previous, [knowledgeBaseId]: { items: refreshed.items, loading: false, error: "" } }));
      }));
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  async function handleDeleteConversation(conversation: ConversationRecord) {
    if (!window.confirm(`Delete chat “${conversation.title}”? This cannot be undone.`)) return;
    try {
      await request<void>(`/conversations/${conversation.id}`, token, { method: "DELETE" });
      if (conversationId === conversation.id) { setConversationId(null); setMessages([]); }
      await refreshConversationHistory();
    } catch (error) { setErrorMessage(getErrorMessage(error)); }
  }

  async function handleDeleteKnowledgeBase(knowledgeBase: KnowledgeBase) {
    void openDeleteConfirmation({ kind: "folder", knowledgeBase });
  }

  function promptRename(label: string, currentName: string, save: (name: string) => void) {
    const value = window.prompt(`Rename ${label}`, currentName);
    if (value?.trim() && value.trim() !== currentName) save(value.trim());
  }

  async function sendChatPayload(payload: ChatRequestPayload, clientId: string, isRetry = false) {
    setIsBusy(true);
    setBusyMessage(isRetry ? "Retrying your question..." : "Searching your documents...");
    setErrorMessage("");
    if (isRetry) setRetryingMessageId(clientId);
    setMessages((previous) => {
      const existing = previous.some((message) => message.client_id === clientId);
      const streamingMessage: ChatMessage = {
        client_id: clientId,
        role: "assistant",
        content: "",
        question: payload.question,
        is_streaming: true,
      };
      return existing
        ? previous.map((message) => message.client_id === clientId ? streamingMessage : message)
        : [...previous, streamingMessage];
    });

    try {
      const response = await request<ChatResponse>("/chat/stream", token, {
        method: "POST",
        body: JSON.stringify(payload),
        headers: { Accept: "text/event-stream" },
      }, (event: ChatStreamEvent) => {
        if (event.type === "status") {
          setBusyMessage(event.message || "Searching your documents...");
        } else if (event.type === "token") {
          setBusyMessage("Writing your answer...");
          setMessages((previous) => previous.map((message) => message.client_id === clientId
            ? { ...message, content: message.content + event.text, is_streaming: true }
            : message));
        } else if (event.type === "replace") {
          setMessages((previous) => previous.map((message) => message.client_id === clientId
            ? { ...message, content: "", is_streaming: true }
            : message));
        }
      });
      setConversationId(response.conversation_id);
      setMessages((previous) => [
        ...previous.filter((message) => message.client_id !== clientId),
        {
          client_id: clientId,
          message_id: response.assistant_message_id,
          role: "assistant",
          content: response.answer,
          is_streaming: false,
          question: payload.question,
          sources: response.sources,
          confidence_label: response.confidence_label,
          confidence_score: response.confidence_score,
          answer_language: response.answer_language,
        },
      ]);
      void refreshConversationHistory();
    } catch (error) {
      const content = `I couldn't get an answer this time. ${getErrorMessage(error)}`;
      setMessages((previous) => {
        const existingFailure = previous.some((message) => message.client_id === clientId);
        if (existingFailure) {
          return previous.map((message) => message.client_id === clientId
            ? { ...message, content, is_error: true }
            : message);
        }
        return [...previous, {
          client_id: clientId,
          role: "assistant",
          content,
          question: payload.question,
          is_error: true,
          retry_payload: payload,
        }];
      });
    } finally {
      setIsBusy(false);
      setRetryingMessageId(null);
    }
  }

  function retryChatMessage(message: ChatMessage) {
    if (isBusy || !message.client_id || !message.retry_payload) return;
    void sendChatPayload(message.retry_payload, message.client_id, true);
  }

  /** Send a question and display the AI answer with its document sources. */
  async function handleSendQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim() || isBusy) return;
    const discoveryQuestion = question.trim();
    const asksToFindSomething = /\b(find|locate|search)\b.{0,100}\b(file|files|document|documents|chat|chats|conversation|conversations|folder|folders)\b|\b(which|where)\b.{0,80}\b(file|document|chat|conversation|folder)\b|\b(list|show me|what)\b.{0,60}\b(files|documents|chats|conversations)\b|\b(old chat|past chat|chat history|previous conversation)\b/i.test(discoveryQuestion);
    if (asksToFindSomething) {
      setQuestion(""); setErrorMessage(""); setInitialFinderQuery(discoveryQuestion); setIsFinderOpen(true);
      return;
    }
    const readyFolderDocuments = documents.filter((document) => document.status === "ready");
    if (["folder", "folder_library"].includes(chatScope) && !selectedKnowledgeBaseId) {
      setErrorMessage("Please select a folder before starting a chat.");
      return;
    }
    if (chatScope === "folder" && readyFolderDocuments.length === 0) {
      setErrorMessage("This folder has no ready documents yet. Upload a PDF, Word, PowerPoint, Excel, text, CSV, Markdown, JSON, HTML, or image file and wait until it is ready before chatting.");
      return;
    }
    if (["document", "document_library"].includes(chatScope) && !selectedDocumentId) {
      const firstName = userProfile?.full_name.trim().split(/\s+/)[0] || "there";
      const whereToFindFiles = window.matchMedia("(max-width: 700px)").matches
        ? "Tap the folder button at the top of the screen to open the file list."
        : "Your files are in the left sidebar.";
      setMessages((previous) => [...previous, {
        role: "assistant",
        content: `# Choose a file first\n\nHello ${firstName}, please choose a file or document that you want to ask about. ${whereToFindFiles} If there is no folder yet, create one in the sidebar first, then use **Add files** to upload a document. After selecting a file, ask for a summary, an explanation, or anything else about it.`,
      }]);
      setQuestion("");
      setErrorMessage("");
      return;
    }

    const submittedQuestion = question.trim();
    const payload: ChatRequestPayload = {
      scope_type: chatScope,
      scope_id: ["document", "document_library"].includes(chatScope)
        ? selectedDocumentId
        : chatScope === "library" ? libraryCollectionId : selectedKnowledgeBaseId,
      library_collection_id: ["library", "folder_library", "document_library"].includes(chatScope)
        ? libraryCollectionId
        : null,
      library_document_id: chatScope === "library" ? libraryDocumentId : null,
      question: submittedQuestion,
      conversation_id: conversationId,
      visibility: conversationVisibility,
    };
    const clientId = crypto.randomUUID();
    setQuestion("");
    setMessages((previous) => [
      ...previous,
      { role: "user", content: submittedQuestion, actor_name: userProfile?.full_name },
    ]);
    await sendChatPayload(payload, clientId);
  }

  function openMeetingNotes() {
    setMeetingNotesError("");
    setMeetingNotesSavedMessage("");
    setIsChoosingNotesFolder(false);
    setIsMeetingNotesOpen(true);
  }

  function chooseMeetingNotesFolder() {
    if (!meetingNotes.trim()) {
      setMeetingNotesError("Write some notes before saving.");
      return;
    }
    const defaultFolder = meetingNotesFolders.find((folder) => folder.id === selectedKnowledgeBaseId)
      ?? meetingNotesFolders[0];
    setMeetingNotesFolderId((current) =>
      meetingNotesFolders.some((folder) => folder.id === current) ? current : defaultFolder?.id ?? "");
    setMeetingNotesError("");
    setIsChoosingNotesFolder(true);
  }

  async function handleOrganizeMeetingNotes() {
    if (!meetingNotes.trim() || isOrganizingNotes) return;
    setIsOrganizingNotes(true);
    setMeetingNotesError("");
    try {
      const response = await request<{ formatted_notes: string }>("/chat/organize-notes", token, {
        method: "POST",
        body: JSON.stringify({
          notes: meetingNotes,
          knowledge_base_id: selectedKnowledgeBaseId || null,
        }),
      });
      if (!response.formatted_notes.trim()) {
        throw new Error("The AI returned empty notes. Your draft is unchanged; please try again.");
      }
      setMeetingNotes(response.formatted_notes);
      setMeetingNotesOrganized(true);
    } catch (error) {
      setMeetingNotesError(getErrorMessage(error));
    } finally {
      setIsOrganizingNotes(false);
    }
  }

  async function saveMeetingNotes() {
    const folder = meetingNotesFolders.find((item) => item.id === meetingNotesFolderId);
    if (!folder) {
      setMeetingNotesError("Choose a folder where you have permission to add files.");
      return;
    }
    if (!meetingNotes.trim() || isSavingMeetingNotes) return;

    setIsSavingMeetingNotes(true);
    setMeetingNotesError("");
    const titleFromNotes = meetingNotes.match(/^#\s+(.+)$/m)?.[1]?.trim();
    const filenameStem = (titleFromNotes || `Meeting notes ${new Date().toISOString().slice(0, 10)}`)
      .replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/[. ]+$/g, "")
      .slice(0, 100) || "Meeting notes";
    const file = new File([meetingNotes], `${filenameStem}.md`, { type: "text/markdown" });

    try {
      const prepared = await request<{ uploads: CloudinaryUploadSession[] }>(
        `/knowledge-bases/${folder.id}/documents/upload-sessions`,
        token,
        {
          method: "POST",
          body: JSON.stringify({ files: [{ filename: file.name, size_bytes: file.size }] }),
        },
      );
      const session = prepared.uploads[0];
      if (!session) throw new Error("The secure upload could not be prepared. Please try again.");
      await uploadToCloudinary(file, session);

      const completionPath = `/knowledge-bases/${folder.id}/documents/upload-sessions/${session.document_id}/complete`;
      let completionError: unknown;
      for (let attempt = 0; attempt < 3; attempt += 1) {
        try {
          await request<DocumentUploadResponse>(completionPath, token, { method: "POST" });
          completionError = undefined;
          break;
        } catch (error) {
          completionError = error;
          if (attempt < 2) await new Promise((resolve) => window.setTimeout(resolve, 800 * (attempt + 1)));
        }
      }
      if (completionError) throw completionError;

      setMeetingNotes("");
      setMeetingNotesOrganized(false);
      setIsChoosingNotesFolder(false);
      setMeetingNotesSavedMessage(`${file.name} was saved to ${folder.name} and is being prepared.`);
      try {
        const response = await request<DocumentListResponse>(`/knowledge-bases/${folder.id}/documents`, token);
        setFolderDocuments((previous) => ({
          ...previous,
          [folder.id]: { items: response.items, loading: false, error: "" },
        }));
        if (folder.id === selectedKnowledgeBaseId) setDocuments(response.items);
      } catch (error) {
        setMeetingNotesError(`Your notes were saved, but the folder list could not be refreshed: ${getErrorMessage(error)}`);
      }
    } catch (error) {
      setMeetingNotesError(getErrorMessage(error));
    } finally {
      setIsSavingMeetingNotes(false);
    }
  }

  async function submitAnswerFeedback(message: ChatMessage, rating: "up" | "down" | "report") {
    if (!message.message_id || !token) return;
    let comment: string | undefined;
    if (rating === "report") {
      comment = window.prompt("What seems wrong with this answer? (Optional)")?.trim() || undefined;
      if (comment === undefined && window.confirm("Send the report without a comment?")) {
        // Continue without a comment.
      } else if (comment === undefined) return;
    }
    try {
      await request(`/messages/${message.message_id}/feedback`, token, { method: "POST", body: JSON.stringify({ rating, comment }) });
      setMessages((previous) => previous.map((item) => item.message_id === message.message_id ? { ...item, feedback_status: rating } : item));
    } catch (error) { setErrorMessage(getErrorMessage(error)); }
  }

  async function shareAnswerWithReaders(message: ChatMessage) {
    if (
      !activeReadingSession ||
      activeReadingSession.documentId !== selectedDocumentId ||
      chatScope !== "document" ||
      !message.message_id ||
      !message.question
    ) return;
    setSharingAnswerId(message.message_id);
    try {
      const sharedAnswer = await request<SharedReadingAnswer>(
        `/reading-sessions/${activeReadingSession.id}/shared-answer`,
        token,
        {
          method: "POST",
          body: JSON.stringify({
            question: message.question,
            answer: message.content,
            sources: (message.sources ?? []).map((source) => ({
              document_id: source.document_id,
              filename: source.filename,
              page_number: source.page_number,
              excerpt: source.excerpt,
              source_type: source.source_type ?? "document",
              section_title: source.section_title,
            })),
          }),
        },
      );
      setMessages((previous) => previous.map((item) => item.message_id === message.message_id
        ? { ...item, shared_with_readers: true, shared_broadcast_id: sharedAnswer.id }
        : item));
    } catch (error) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setSharingAnswerId(null);
    }
  }

  if (policyPath.startsWith('/policies')) return <PoliciesHubPage initialPath={policyPath}/>;

  if (legalPage) {
    return <Suspense fallback={<div className="app-loading" role="status">Loading…</div>}><TermsPrivacy document={legalPage} onOpen={setLegalPage} onBack={() => setLegalPage(null)} /></Suspense>;
  }

  if (sessionChecking) return (
    <div className="app-loading session-loading" role="status" aria-live="polite" aria-busy="true">
      <span className="session-loading-dots" aria-hidden="true"><i /><i /><i /></span>
      <span>Getting things ready…</span>
    </div>
  );

  if (activePage === "help") return <HelpCenterPage onBack={() => { window.history.replaceState({}, "", "/"); setActivePage("workspace"); }} onOpenPolicies={() => { window.history.pushState({}, "", "/policies"); setPolicyPath('/policies'); }} />;
  if (activePage === "language" && token) return <Suspense fallback={<div className="app-loading" role="status">Loading language tools…</div>}><LanguagePage token={token} knowledgeBases={knowledgeBases} initialDocumentId={languageDocumentId} onBack={() => { window.history.replaceState({}, "", "/"); setActivePage("workspace"); }} /></Suspense>;

  if (activePage === 'data-processing' && token) return <Suspense fallback={<div className="app-loading" role="status">Loading data processing details…</div>}><DataProcessingPage token={token} onBack={() => setActivePage(consentRequired ? 'workspace' : 'settings')} /></Suspense>;

  if (consentRequired && token) return (
    <main className="privacy-consent-screen">
      <section className="privacy-consent-card">
        <ShieldCheck size={30}/><div className="help-section-heading"><h1>Please review the updated notices</h1><HelpLink helpId="notices.consent"/></div>
        <p>To continue using DocuMind AI, review and accept the current Terms and Privacy Notice. Your acceptance is saved with the version and time.</p>
        <p><strong>Terms version:</strong> {consentVersions.terms_version} · <strong>Privacy version:</strong> {consentVersions.privacy_version}</p>
        <div className="settings-links"><button type="button" onClick={() => openLegalPage('terms')}>Read Terms</button><button type="button" onClick={() => openLegalPage('privacy')}>Read Privacy Notice</button><button type="button" onClick={() => setActivePage('data-processing')}>See data processing details</button></div>
        {errorMessage&&<p className="error" role="alert">{errorMessage}</p>}
        <button className="admin-primary" type="button" disabled={consentBusy} onClick={() => void acceptCurrentNotices()}>{consentBusy?'Saving acceptance…':'Accept current notices'}</button>
        <button className="auth-toggle" type="button" onClick={() => void handleLogout()}>Sign out</button>
      </section>
    </main>
  );

  // Before login, show only the authentication form.
  if (!token) {
    return (
      <div className="auth-wrap">
        <div className="auth-admin-entry">
          <button className="auth-admin-dot" type="button" aria-label="Open account tools" aria-expanded={showAdminMenu} title="Account tools" onClick={() => setShowAdminMenu((open) => !open)}><span /></button>
          {showAdminMenu && (
            <div className="auth-admin-menu" role="menu" aria-label="Account tools">
          <button type="button" role="menuitem" onClick={() => { setIsRegistering(false); setIsAdminLogin(true); setShowAdminBootstrap(false); setShowAdminMenu(false); setHasAcceptedTerms(false); setErrorMessage(""); setSuccessMessage(""); setPassword(""); }}>Admin sign in</button>
              {adminBootstrapAvailable
                ? <button type="button" role="menuitem" onClick={() => { setIsAdminLogin(false); setShowAdminBootstrap(true); setShowAdminMenu(false); setHasAcceptedTerms(false); setFullName(""); setEmail(""); setPassword(""); setAdminSetupCode(""); setErrorMessage(""); }}>Set up first administrator</button>
                : <p>{adminBootstrapStatus === "loading"
                  ? "Checking administrator setup…"
                  : adminBootstrapStatus === "error"
                    ? "Could not check setup status. Admin sign-in is still available."
                    : !adminBootstrapConfigured
                      ? "To set up the first admin, configure ADMIN_BOOTSTRAP_CODE on the backend."
                      : adminAccountExists
                        ? "An administrator is already set up. Sign in with that account."
                        : "First-time setup is unavailable."}</p>}
            </div>
          )}
        </div>
        <div className="auth-content">
        {showAdminBootstrap && adminBootstrapAvailable ? (
        <form className="auth-card" onSubmit={handleAdminBootstrap}>
          <div className="brand"><BookOpen /> DocuMind <span>AI</span></div>
          <div className="help-section-heading"><h1>First administrator setup</h1><HelpLink helpId="auth.admin-setup"/></div>
          <p>This one-time setup is available until the first super administrator is registered.</p>
          <input required minLength={2} maxLength={150} placeholder="Full name" value={fullName} onChange={(event) => setFullName(event.target.value)} />
          <input type="email" required placeholder="Email address" value={email} onChange={(event) => setEmail(event.target.value)} />
          <input type="password" required minLength={8} maxLength={128} autoComplete="new-password" placeholder="Password (at least 8 characters)" value={password} onChange={(event) => setPassword(event.target.value)} />
          <input type="password" required minLength={16} maxLength={256} autoComplete="off" placeholder="Private setup code" value={adminSetupCode} onChange={(event) => setAdminSetupCode(event.target.value)} />
          <div className="auth-terms">
            <label><input type="checkbox" required checked={hasAcceptedTerms} onChange={(event) => setHasAcceptedTerms(event.target.checked)} /><span>I agree to the</span></label>
            <a href="/policies/terms-of-service" target="_blank" rel="noreferrer">Terms of Service</a><span>and</span>
            <a href="/policies/privacy-policy" target="_blank" rel="noreferrer">Privacy Policy</a><span>.</span>
          </div>
          {errorMessage && <p className="error">{errorMessage}</p>}
          <button disabled={isBusy}>{isBusy ? "Please wait..." : "Register first administrator"}</button>
          <p><button type="button" className="auth-toggle" onClick={() => { setShowAdminBootstrap(false); setErrorMessage(""); }}>Back to sign in</button></p>
        </form>
        ) : <form className={`auth-card ${isRegistering ? "auth-card-register" : ""}`} autoComplete="off" noValidate onSubmit={adminPasswordReset ? handleAdminPasswordReset : handleAuthentication}>
          <div className="brand">
            <BookOpen /> DocuMind <span>AI</span>
          </div>

          <div className="help-section-heading"><h1>{isRegistering ? "Create your account" : adminPasswordReset ? "Reset administrator password" : isAdminLogin ? "Administrator sign in" : "Welcome back"}</h1><HelpLink helpId={isRegistering ? "auth.create-account" : "auth.sign-in"}/></div>
          <p>{adminPasswordReset ? "Use your recovery authenticator to choose a new password." : isAdminLogin ? "Sign in with the email and password for your administrator account." : "Turn your documents into trusted answers."}</p>

          {isRegistering && (
            <div className="auth-terms auth-google-terms">
              <label>
                <input type="checkbox" required checked={hasAcceptedTerms} onChange={(event) => setHasAcceptedTerms(event.target.checked)} />
                <span>I agree to the</span>
              </label>
              <a href="/policies/terms-of-service" target="_blank" rel="noreferrer">Terms of Service</a>
              <span>and</span>
              <a href="/policies/privacy-policy" target="_blank" rel="noreferrer">Privacy Policy</a>
              <span>.</span>
            </div>
          )}

          {!isAdminLogin && !adminPasswordReset && <Suspense fallback={<div className="google-options-loading" role="status">Loading sign-in options…</div>}><GoogleSignIn
            mode={isRegistering ? "register" : "login"}
            acceptedTerms={hasAcceptedTerms}
            onCredential={(credential, mode, accepted) => void handleGoogleSignIn(credential, mode, accepted)}
          /></Suspense>}

          {adminPasswordReset ? (
            <div className="auth-register-fields">
              <label>Administrator email<input type="email" required autoComplete="username" placeholder="admin@example.com" value={email} onChange={event=>setEmail(event.target.value)}/></label>
              <label>Recovery authenticator code<input required inputMode="numeric" autoComplete="one-time-code" value={totpCode} onChange={event=>setTotpCode(event.target.value.replace(/\D/g,'').slice(0,6))}/></label>
              <label>New password<input type="password" required minLength={8} maxLength={128} autoComplete="new-password" value={password} onChange={event=>setPassword(event.target.value)}/></label>
              <label>Confirm new password<input type="password" required minLength={8} maxLength={128} autoComplete="new-password" value={confirmPassword} onChange={event=>setConfirmPassword(event.target.value)}/></label>
            </div>
          ) : isRegistering ? (
            <div className="auth-register-fields">
              <label>Full name<input required minLength={2} maxLength={150} autoComplete="off" placeholder="Your full name" value={fullName} onChange={(event) => setFullName(event.target.value)} /></label>
              <label>Email address<input type="email" required autoComplete="off" placeholder="you@example.com" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
              <label>Password<input type="password" required minLength={8} maxLength={128} autoComplete="new-password" placeholder="At least 8 characters" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
              <label>Confirm password<input type="password" required minLength={8} maxLength={128} autoComplete="new-password" placeholder="Enter your password again" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} /></label>
              {confirmPassword && password !== confirmPassword && (
                <p className="error password-mismatch" role="status">Passwords do not match. Please check and try again.</p>
              )}
            </div>
          ) : (
            <>
              <input type="email" required autoComplete="off" placeholder="Email address" value={email} onChange={(event) => setEmail(event.target.value)} />
              <input type="password" required autoComplete="current-password" placeholder="Password" value={password} onChange={(event) => setPassword(event.target.value)} />
            </>
          )}

          {isRegistering && (
            <p className="muted">
              Use at least 8 characters.
            </p>
          )}

          {errorMessage && <p className="error">{errorMessage}</p>}
          {successMessage && <p className="success" role="status">{successMessage}</p>}

          <button disabled={isBusy}>
            {isBusy
              ? adminPasswordReset ? "Resetting password..." : isRegistering ? "Creating account..." : "Signing in..."
            : adminPasswordReset ? "Reset administrator password" : isRegistering
                ? "Create account"
                : "Sign in"}
          </button>

          <p>
            <button
              type="button"
              className="auth-toggle"
              onClick={() => {
                const returningFromRecovery = adminPasswordReset;
                if (returningFromRecovery) { setAdminPasswordReset(false); setTotpCode(""); setConfirmPassword(""); setPassword(""); }
                else setIsRegistering(!isRegistering);
                setIsAdminLogin(returningFromRecovery);
                setConfirmPassword("");
                setHasAcceptedTerms(false);
                setErrorMessage("");
                setSuccessMessage("");
              }}
            >
                {isRegistering
                ? "Already have an account? Sign in"
                : adminPasswordReset ? "Back to administrator sign in" : isAdminLogin ? "Back to regular sign in" : "New here? Create an account"}
            </button>
          </p>
          {!isRegistering && isAdminLogin && !adminPasswordReset && <p><button type="button" className="auth-toggle" onClick={()=>{setAdminPasswordReset(true);setErrorMessage("");setSuccessMessage("");setPassword("");}}>Forgot admin password?</button></p>}
        </form>}
        <nav className="auth-legal-nav" aria-label="Legal information">
          <button type="button" onClick={() => openLegalPage("terms")}>Terms of service</button>
          <span aria-hidden="true">·</span>
          <button type="button" onClick={() => openLegalPage("privacy")}>Privacy notice</button>
          <span aria-hidden="true">·</span><button type="button" onClick={help.openHelpCenter}>Help Center</button>
        </nav>
        </div>
      </div>
    );
  }

  if (activePage === "library") return <Suspense fallback={<div className="app-loading" role="status">Loading library…</div>}><LibraryPage token={token} onBack={() => setActivePage("workspace")} onAsk={(collectionId) => { setLibraryCollectionId(collectionId); setLibraryDocumentId(null); setLibraryDocumentTitle(""); setSelectedKnowledgeBaseId(""); setSelectedDocumentId(""); setSharedChatDocument(null); setChatScope("library"); clearCurrentConversation(); setActivePage("workspace"); }} onAskDocument={openLibraryDocumentAI} /></Suspense>;
  if (activePage === "shared-documents") return <Suspense fallback={<div className="app-loading" role="status">Loading shared documents…</div>}><SharedDocumentsPage token={token} onBack={() => setActivePage("workspace")} onAskAI={openSharedDocumentAI} onCompareConstitution={(document) => void compareWithConstitution(document.document_id, document)} /></Suspense>;
  if (activePage === "settings") return (
    <main className="settings-wrap">
      <section className="settings-card">
        <button className="legal-back" type="button" onClick={() => setActivePage("workspace")}><ChevronLeft size={17} /> Back to workspace</button>
        <div className="settings-heading"><SettingsIcon size={23} /><div className="help-section-heading"><h1>Account settings</h1><HelpLink helpId="account.settings"/></div><p>Manage your session and find service information.</p></div>
        <section className="settings-detail"><div className="help-section-heading"><h2>Signed-in account</h2><HelpLink helpId="account.profile"/></div><p><strong>Name</strong><span>{userProfile?.full_name ?? "Loading account…"}</span></p><p><strong>Email</strong><span>{userProfile?.email ?? ""}</span></p></section>
        <Suspense fallback={<section className="settings-detail" role="status">Loading answer language settings…</section>}><AnswerLanguageSettings token={token} /></Suspense>
        <section className="settings-detail"><div className="help-section-heading"><h2>Plan and billing</h2><HelpLink helpId="billing.plans"/></div><p>Review your plan or subscription payment status.</p><button type="button" onClick={() => { setBillingOrganizationId(null); setActivePage("billing"); }}><CreditCard size={16} /> Open plan &amp; billing</button></section>
        <Suspense fallback={<section className="settings-detail" role="status">Loading WhatsApp settings…</section>}><WhatsAppSettings token={token} /></Suspense>
        <Suspense fallback={<section className="settings-detail" role="status">Loading automation settings…</section>}><AutomationSettings token={token} /></Suspense>
        <section className="settings-detail"><div className="help-section-heading"><h2>Policies and privacy</h2><HelpLink helpId="privacy.data-rights"/></div><div className="settings-links">{[['terms-of-service','Terms of service'],['privacy-policy','Privacy policy'],['cookies-local-storage','Cookies and local storage'],['acceptable-use','Acceptable use'],['ai-accuracy','AI and accuracy'],['billing-refunds','Billing and refunds'],['data-processing-providers','Data processing and providers'],['data-rights-deletion','Data rights and deletion'],['security','Security'],['children-schools','Children and schools'],['professional-users','Professional users'],['library-content','Library content'],['whatsapp-messaging','WhatsApp messaging'],['complaints-contact','Complaints and contact'],['organization-admin','Organization admins']].map(([slug,label])=><a key={slug} href={`/policies/${slug}`}>{label}</a>)}</div></section>
        <section className="settings-detail"><div className="help-section-heading"><h2>Data processing</h2><HelpLink helpId="privacy.data-processing"/></div><p>Review which service providers process information and what each provider is used for.</p><button type="button" onClick={() => setActivePage("data-processing")}>Open data processing page</button></section>
        <section className="settings-detail privacy-export-card"><div className="help-section-heading"><h2>Download all my data</h2><HelpLink helpId="privacy.export"/></div><p>Prepare a ZIP containing your personal folder metadata, original files, conversation JSON and PDF exports. Organization-owned data is excluded.</p><button className="admin-secondary" type="button" disabled={privacyExportBusy} onClick={()=>void requestPersonalExport()}>{privacyExportBusy?'Requesting export…':'Request my data ZIP'}</button><button type="button" onClick={()=>void refreshPrivacyExports()}>Refresh export status</button><div className="privacy-export-list">{privacyExports.map(item=><p key={item.id}><strong>{item.status}</strong> · {new Date(item.created_at).toLocaleString()} {item.error&&<span className="error"> · {item.error}</span>}{item.download_url&&<a href={item.download_url} rel="noreferrer">Download ZIP</a>}</p>)}</div></section>
        <section className="settings-detail privacy-danger-zone"><div className="help-section-heading"><h2>Delete my account and personal data</h2><HelpLink helpId="privacy.account-deletion"/></div><p>This queues removal of your account, personal folders, original files, vectors, conversations, reminders, and linked WhatsApp account. Transfer or delete organizations you own first. Permanent audit records retain minimal identifiers as evidence of the deletion.</p><button className="danger-button" type="button" onClick={()=>void requestAccountDeletion()}>Request account deletion</button>{errorMessage&&<p className="error" role="alert">{errorMessage}</p>}{successMessage&&<p role="status">{successMessage}</p>}</section>
        <button className="settings-signout" type="button" onClick={handleLogout}><LogOut size={17} /> Sign out of this account</button>
      </section>
    </main>
  );

  if (activePage === "admin") return <Suspense fallback={<div className="app-loading" role="status">Loading admin tools…</div>}><AdminDashboard token={token} onBack={() => setActivePage("workspace")} onLogout={() => void handleLogout()} /></Suspense>;
  if (activePage === "organizations") return <Suspense fallback={<div className="app-loading" role="status">Loading organizations…</div>}><OrganizationsPage token={token} selectedId={activeOrganizationId} onSelect={(id) => { setActiveOrganizationId(id); void refreshOrganizations(); }} onBack={() => { void refreshOrganizations(); setActivePage("workspace"); }} onBilling={(id) => { setBillingOrganizationId(id); setActivePage("billing"); }} /></Suspense>;
  if (activePage === "billing") return <Suspense fallback={<div className="app-loading" role="status">Loading billing…</div>}><BillingPage token={token} organizationId={billingOrganizationId} onBack={() => setActivePage(billingOrganizationId ? "organizations" : "workspace")} /></Suspense>;
  if (activePage === "upcoming") return <Suspense fallback={<div className="app-loading" role="status">Loading important dates…</div>}><ImportantDates token={token} upcoming onBack={() => setActivePage("workspace")} /></Suspense>;
  if (activePage === "tools") return <Suspense fallback={<div className="app-loading" role="status">Loading business tools…</div>}><BusinessToolsPage token={token} isAdmin={!!userProfile?.is_superuser} onBack={() => setActivePage("workspace")} /></Suspense>;
  if (activePage === "schools") return <Suspense fallback={<div className="app-loading" role="status">Loading school tools…</div>}><SchoolToolsPage token={token} onBack={() => setActivePage("workspace")} /></Suspense>;
  if (activePage === "legal") return <Suspense fallback={<div className="app-loading" role="status">Loading legal tools…</div>}><LegalToolsPage token={token} onBack={() => setActivePage("workspace")} onOpenMatter={(id,organizationId) => { setActiveOrganizationId(organizationId ?? ""); setSelectedKnowledgeBaseId(id); setSelectedDocumentId(""); setChatScope("folder"); setConversationVisibility("private"); setActivePage("workspace"); }} /></Suspense>;

  const visibleKnowledgeBases = knowledgeBases.filter((knowledgeBase) => (knowledgeBase.organization_id ?? "") === activeOrganizationId);
  const selectedKnowledgeBase = visibleKnowledgeBases.find(
    (knowledgeBase) => knowledgeBase.id === selectedKnowledgeBaseId
  );
  const activeOrganization = organizations.find((organization) => organization.id === activeOrganizationId);
  const canManageActiveOrg = !activeOrganization || ["owner", "admin"].includes(activeOrganization.role);
  const canUploadToActiveOrg = !activeOrganization || activeOrganization.role !== "viewer";
  const selectedDocument = documents.find((document) => document.id === selectedDocumentId) ?? (sharedChatDocument && sharedChatDocument.document_id === selectedDocumentId ? {
    id: sharedChatDocument.document_id,
    knowledge_base_id: sharedChatDocument.knowledge_base_id,
    original_filename: sharedChatDocument.filename,
    file_size_bytes: sharedChatDocument.file_size_bytes,
    created_at: sharedChatDocument.created_at,
    page_count: sharedChatDocument.page_count,
    status: sharedChatDocument.status,
    progress_stage: sharedChatDocument.progress_stage,
    ocr_used: sharedChatDocument.ocr_used,
    ocr_confidence: sharedChatDocument.ocr_confidence,
    low_ocr_confidence: sharedChatDocument.low_ocr_confidence,
    chunk_count: sharedChatDocument.chunk_count,
    processing_error: sharedChatDocument.processing_error,
    is_archived: sharedChatDocument.is_archived,
    is_pinned: sharedChatDocument.is_pinned,
    shared: true,
  } : undefined);
  const readyFolderDocuments = documents.filter((document) => document.status === "ready");
  const selectedFolderDocumentsLoading = !!selectedKnowledgeBaseId && !!folderDocuments[selectedKnowledgeBaseId]?.loading;
  const selectedFolderDocumentsError = selectedKnowledgeBaseId ? folderDocuments[selectedKnowledgeBaseId]?.error ?? "" : "";
  const hasValidChatScope = chatScope === "library" ? true : chatScope === "folder_library" ? !!selectedKnowledgeBaseId
    : chatScope === "folder"
    ? !!selectedKnowledgeBaseId && readyFolderDocuments.length > 0
    : !!selectedDocumentId && selectedDocument?.status === "ready";
  const examplePrompts = [
    { label: "Find a file or old chat", prompt: "Find the file that mentions a payment deadline." },
    { label: "Prepare a teaching pack", prompt: "Using only the selected document, prepare a practical teacher-ready lesson pack. Include: topic and learning objectives (mark anything the source does not specify as 'Teacher to fill in'), a brief lesson sequence, a clear explanation with examples, one activity requiring few or no special materials, practice at support/standard/challenge levels, a short formative quiz with answer key, and likely misconceptions with follow-up suggestions. Cite source numbers like [1] beside claims. Keep it clear, printable, and easy to adapt. Do not invent curriculum requirements." },
    { label: "Make a teaching summary", prompt: "Create a clear teaching summary of this document: main ideas, learning objectives only where stated, key terms, worked examples, and a short recap. Use plain language and cite source numbers like [1]." },
    { label: "Create learner practice", prompt: "Create a short practice sheet from this document with questions at three difficulty levels, then provide a separate answer key with source citations. Do not introduce facts outside the document." },
    { label: "Create a quick quiz", prompt: "Create 8 questions from this document: a mix of multiple-choice and short-answer questions, followed by a cited answer key. Keep the questions suitable for classroom formative assessment." },
    { label: "Explain the key ideas", prompt: "Explain the most important ideas in this document in simple language, using examples from the document where helpful. Cite the supporting source numbers like [1]." },
  ];

  // After login, show the sidebar, document list, and chat panel.
  return (
    <div className={`shell${isDesktopSidebarCollapsed ? " desktop-sidebar-collapsed" : ""}`}>
      <div className="mobile-topbar">
        <button
          className="folder-menu-trigger"
          type="button"
          aria-label="Open folder sidebar"
          aria-expanded={isMobileSidebarOpen}
          aria-controls="workspace-sidebar"
          onClick={() => setIsMobileSidebarOpen(true)}
        >
          <Menu size={19} />
          <span>{selectedDocument?.original_filename ?? selectedKnowledgeBase?.name ?? "Choose a file"}</span>
        </button>
      </div>

      {isMobileSidebarOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="Close folder sidebar"
          onClick={() => setIsMobileSidebarOpen(false)}
        />
      )}

      <aside
        id="workspace-sidebar"
        className={isMobileSidebarOpen ? "mobile-sidebar-open" : ""}
        style={{ "--sidebar-width": `${Math.min(sidebarWidth, sidebarWidthLimit())}px` } as CSSProperties}
      >
        <div className="sidebar-brand-row">
          <div className="brand"><BookOpen /> DocuMind <span>AI</span></div>
          <button
            className="desktop-sidebar-toggle"
            type="button"
            aria-label="Hide folder sidebar"
            aria-expanded={!isDesktopSidebarCollapsed}
            aria-controls="workspace-sidebar"
            title="Hide folder sidebar"
            onClick={() => setIsDesktopSidebarCollapsed(true)}
          ><ChevronLeft size={18} /></button>
          <button
            className="sidebar-close"
            type="button"
            aria-label="Close folder sidebar"
            onClick={() => setIsMobileSidebarOpen(false)}
          ><X size={20} /></button>
        </div>

        <div className="sidebar-scroll-area">
        <div className="sidebar-section-heading"><div className="smalltitle">FOLDERS</div><HelpLink helpId="workspace.folders"/></div>
        <div className="sidebar-shortcuts">
          <button type="button" className="sidebar-library-link" onClick={() => { setActivePage("library"); setIsMobileSidebarOpen(false); }} title="Public documents"><BookOpen size={17}/><span>Public documents</span></button>
          <button type="button" className="sidebar-library-link" onClick={() => { setActivePage("shared-documents"); setIsMobileSidebarOpen(false); }} title="Shared documents"><Share2 size={17}/><span>Shared documents</span></button>
          <button type="button" className="sidebar-library-link" onClick={() => { openLanguageTool(); setIsMobileSidebarOpen(false); }} title="Translate and summarise"><FileText size={17}/><span>Translate and summarise</span></button>
        </div>
        <div className="sidebar-folder-controls">
          <label className="organization-switcher"><span className="visually-hidden">Choose workspace</span>
            <select aria-label="Choose workspace" value={activeOrganizationId} onChange={(event) => { clearCurrentConversation(); setActiveOrganizationId(event.target.value); setSelectedKnowledgeBaseId(""); setSelectedDocumentId(""); setDocuments([]); setChatScope("folder"); setConversationVisibility("private"); }}>
              <option value="">Personal folders</option>
              {organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}
            </select>
          </label>
          <button type="button" className="sidebar-manage-teams" onClick={() => { setActivePage("organizations"); setIsMobileSidebarOpen(false); }}>Manage teams</button>
          <details className="sidebar-create-folder">
            <summary><Plus size={17}/> Create a folder</summary>
            <form className="newkb" onSubmit={handleCreateKnowledgeBase}>
              <h3>Folder details</h3>
              <input aria-label="New folder name" placeholder="New folder name" value={newKnowledgeBaseName} onChange={(event) => setNewKnowledgeBaseName(event.target.value)} />
              <button title="Create" aria-label="Create folder" disabled={isBusy || !canManageActiveOrg}><Plus size={18} /></button>
              <label className="sensitive-folder-option"><input type="checkbox" checked={newKnowledgeBaseSensitive} onChange={(event)=>setNewKnowledgeBaseSensitive(event.target.checked)}/><span>Mark new folder sensitive</span></label>
            </form>
          </details>
        </div>

        <nav className="folder-tree" aria-label="Folders and files">
          {visibleKnowledgeBases.map((knowledgeBase) => {
            const isExpanded = expandedKnowledgeBaseIds.has(knowledgeBase.id);
            const folder = folderDocuments[knowledgeBase.id];
            const folderChats = conversationHistory.filter((conversation) => conversation.knowledge_base_id === knowledgeBase.id && conversation.scope_type === "folder");
            return (
              <div className="folder-tree-item" key={knowledgeBase.id}>
                <div className="folder-tree-row">
                  <button
                    className="folder-expand"
                    type="button"
                    aria-label={`${isExpanded ? "Collapse" : "Expand"} ${knowledgeBase.name}`}
                    aria-expanded={isExpanded}
                    onClick={() => void toggleKnowledgeBase(knowledgeBase.id)}
                  >
                    {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                  </button>
                  <button
                    type="button"
                    className={`folder-select ${selectedKnowledgeBaseId === knowledgeBase.id ? "selected" : ""}`}
                    onClick={() => handleSelectKnowledgeBase(knowledgeBase.id)}
                  >
                    <BookOpen size={16} />
                    <span>{knowledgeBase.name}</span>
                    {knowledgeBase.is_archived && <small>Archived</small>}
                    {knowledgeBase.is_pinned && <Pin size={13} aria-label="Pinned" />}
                  </button>
                  {selectedKnowledgeBaseId === knowledgeBase.id && canUploadToActiveOrg && (
                    <button
                      className="folder-add-files"
                      type="button"
                      aria-label={`Add files to ${knowledgeBase.name}`}
                      title={`Add files to ${knowledgeBase.name}`}
                      onClick={() => { setIsMobileSidebarOpen(false); void openUploadPanel(); }}
                    ><Upload size={15} /></button>
                  )}
                  {canManageActiveOrg && <ItemActionMenu
                    label={knowledgeBase.name}
                    open={openItemMenuId === `folder-${knowledgeBase.id}`}
                    onToggle={() => setOpenItemMenuId((current) => current === `folder-${knowledgeBase.id}` ? null : `folder-${knowledgeBase.id}`)}
                    onClose={() => setOpenItemMenuId(null)}
                    items={[
                      { label: knowledgeBase.is_sensitive ? "Remove sensitive warning" : "Mark folder sensitive", icon: <ShieldCheck size={15} />, onClick: () => void updateItem(`/knowledge-bases/${knowledgeBase.id}`, { is_sensitive: !knowledgeBase.is_sensitive }) },
                      { label: knowledgeBase.is_pinned ? "Unpin" : "Pin", icon: <Pin size={15} />, onClick: () => void updateItem(`/knowledge-bases/${knowledgeBase.id}`, { is_pinned: !knowledgeBase.is_pinned }) },
                      { label: "Rename", icon: <Pencil size={15} />, onClick: () => promptRename("folder", knowledgeBase.name, (name) => void updateItem(`/knowledge-bases/${knowledgeBase.id}`, { name })) },
                      { label: knowledgeBase.is_archived ? "Restore" : "Archive", icon: <Archive size={15} />, onClick: () => void updateItem(`/knowledge-bases/${knowledgeBase.id}`, { is_archived: !knowledgeBase.is_archived }) },
                      { label: "Delete", icon: <Trash2 size={15} />, danger: true, onClick: () => void handleDeleteKnowledgeBase(knowledgeBase) },
                    ]}
                  />}
                </div>
                {isExpanded && (
                  <div className="folder-file-tree" aria-label={`Files in ${knowledgeBase.name}`}>
                    {folder?.loading && <small className="folder-tree-note">Loading files…</small>}
                    {folder?.error && <small className="folder-tree-note error">{folder.error}</small>}
                    {folderChats.length > 0 && <div className="folder-scope-history" aria-label={`Folder-wide chats for ${knowledgeBase.name}`}>
                      <small className="history-empty">Folder chats</small>
                      {folderChats.map((conversation) => <div className={`history-row ${conversationId === conversation.id ? "selected" : ""} ${conversation.is_archived ? "archived" : ""}`} key={conversation.id}>
                        <button className="history-open" type="button" title={conversation.title} disabled={isBusy} onClick={() => void handleOpenConversation(conversation)}><MessageCircle size={13} /><span>{conversation.title || "New folder chat"}</span>{conversation.is_pinned && <Pin size={12} aria-label="Pinned" />}</button>
                        <ItemActionMenu label={conversation.title} open={openItemMenuId === `chat-${conversation.id}`} onToggle={() => setOpenItemMenuId((current) => current === `chat-${conversation.id}` ? null : `chat-${conversation.id}`)} onClose={() => setOpenItemMenuId(null)} items={[
                          { label: conversation.is_pinned ? "Unpin" : "Pin", icon: <Pin size={15} />, onClick: () => void updateItem(`/conversations/${conversation.id}`, { is_pinned: !conversation.is_pinned }) },
                          { label: "Rename", icon: <Pencil size={15} />, onClick: () => promptRename("chat", conversation.title, (title) => void updateItem(`/conversations/${conversation.id}`, { title })) },
                          { label: conversation.is_archived ? "Restore" : "Archive", icon: <Archive size={15} />, onClick: () => void updateItem(`/conversations/${conversation.id}`, { is_archived: !conversation.is_archived }) },
                          { label: "Download", icon: <Download size={15} />, onClick: () => void handleDownloadConversation(conversation) },
                          { label: "Delete", icon: <Trash2 size={15} />, danger: true, onClick: () => void handleDeleteConversation(conversation) },
                        ]} />
                      </div>)}
                    </div>}
                    {!folder?.loading && !folder?.error && folder?.items.map((document) => {
                      const isDocumentExpanded = expandedDocumentIds.has(document.id);
                      const documentChats = conversationHistory.filter((conversation) => conversation.document_id === document.id);
                      return (
                        <div className="document-tree-node" key={document.id}>
                          <div className="document-tree-row">
                            <button
                              className="document-expand"
                              type="button"
                              aria-label={`${isDocumentExpanded ? "Collapse" : "Expand"} chat history for ${document.original_filename}`}
                              aria-expanded={isDocumentExpanded}
                              onClick={() => toggleDocumentHistory(document.id)}
                            >
                              {isDocumentExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                            </button>
                            <button type="button" className="document-read-original" title="Read original" aria-label={`Read original ${document.original_filename}`} onClick={() => setReadingDocument(document)}>
                              <BookOpen size={15} aria-hidden="true" />
                            </button>
                            <button
                              className={`folder-file-row ${selectedDocumentId === document.id ? "selected" : ""}`}
                              title={document.original_filename}
                              type="button"
                              disabled={document.status !== "ready"}
                              aria-pressed={selectedDocumentId === document.id}
                              onClick={() => handleSelectDocument(knowledgeBase.id, document.id)}
                            >
                              <FileText size={14} />
                              <span>{document.original_filename}</span>
                              {knowledgeBase.organization_id && document.uploaded_by_name && <small title={document.uploaded_by_email ?? ""}>by {document.uploaded_by_name}</small>}
                              {document.is_archived && <small>archived</small>}
                              {document.is_pinned && <Pin size={12} aria-label="Pinned" />}
                              {document.status !== "ready" && (
                                <small>{document.status === "failed" ? "Could not prepare file" : document.progress_stage === "uploading" ? "Waiting for processing worker…" : document.progress_stage === "ocr" ? "Reading scanned pages…" : document.progress_stage === "embedding" ? "Building search index…" : document.status === "processing" ? "Extracting text…" : "Waiting"}</small>
                              )}
                            </button>
                            {(canManageActiveOrg || document.status === "ready") && <ItemActionMenu
                              label={document.original_filename}
                              open={openItemMenuId === `document-${document.id}`}
                              onToggle={() => setOpenItemMenuId((current) => current === `document-${document.id}` ? null : `document-${document.id}`)}
                              onClose={() => setOpenItemMenuId(null)}
                              items={[
                                { label: "Read original", icon: <BookOpen size={15} />, onClick: () => setReadingDocument(document) },
                                ...(document.status === "ready" ? [
                                  { label: "Use AI to make your work easy", icon: <MessageCircle size={15} />, onClick: () => handleSelectDocument(knowledgeBase.id, document.id) },
                                  { label: "Translate and summarise", icon: <FileText size={15} />, onClick: () => openLanguageTool(document.id) },
                                  { label: "Important dates", icon: <CalendarDays size={15} />, onClick: () => { handleSelectDocument(knowledgeBase.id, document.id); setIsImportantDatesOpen(true); } },
                                ] : []),
                                ...(canManageActiveOrg && !document.shared ? [
                                { label: document.is_pinned ? "Unpin" : "Pin", icon: <Pin size={15} />, onClick: () => void updateItem(`/knowledge-bases/${knowledgeBase.id}/documents/${document.id}`, { is_pinned: !document.is_pinned }) },
                                { label: "Rename", icon: <Pencil size={15} />, onClick: () => promptRename("file", document.original_filename, (original_filename) => void updateItem(`/knowledge-bases/${knowledgeBase.id}/documents/${document.id}`, { original_filename })) },
                                { label: document.is_archived ? "Restore" : "Archive", icon: <Archive size={15} />, onClick: () => void updateItem(`/knowledge-bases/${knowledgeBase.id}/documents/${document.id}`, { is_archived: !document.is_archived }) },
                                { label: "Delete", icon: <Trash2 size={15} />, danger: true, onClick: () => handleDeleteDocument(knowledgeBase.id, document) },
                                ] : []),
                              ]}
                            />}
                          </div>
                          {document.status === "failed" && (
                            <div className="folder-document-failure" role="alert">
                              <small>{friendlyProcessingError(document.processing_error)}</small>
                              <button type="button" onClick={() => handleDeleteDocument(knowledgeBase.id, document)}>
                                Delete and try another file
                              </button>
                            </div>
                          )}
                          {document.status === "ready" && document.low_ocr_confidence && (
                            <div className="ocr-quality-warning" role="status">Some text in this scan may be hard to read{document.ocr_confidence !== null ? ` (${Math.round(document.ocr_confidence)}% clear)` : ""}. Check important details against the original.</div>
                          )}
                          {isDocumentExpanded && (
                            <div className="document-chat-list" aria-label={`Chats about ${document.original_filename}`}>
                              {isHistoryLoading && <small className="history-empty">Loading chats…</small>}
                              {!isHistoryLoading && documentChats.length === 0 && (
                                <small className="history-empty">No chats for this document yet.</small>
                              )}
                              {documentChats.map((conversation) => (
                                <div className={`history-row ${conversationId === conversation.id ? "selected" : ""} ${conversation.is_archived ? "archived" : ""}`} key={conversation.id}>
                                  <button
                                    className="history-open"
                                    type="button"
                                    title={conversation.title}
                                    disabled={isBusy}
                                    onClick={() => void handleOpenConversation(conversation)}
                                  >
                                    <MessageCircle size={13} />
                                    <span>{conversation.title || "New conversation"}</span>
                                    {conversation.is_pinned && <Pin size={12} aria-label="Pinned" />}
                                  </button>
                                  <ItemActionMenu
                                    label={conversation.title}
                                    open={openItemMenuId === `chat-${conversation.id}`}
                                    onToggle={() => setOpenItemMenuId((current) => current === `chat-${conversation.id}` ? null : `chat-${conversation.id}`)}
                                    onClose={() => setOpenItemMenuId(null)}
                                    items={[
                                      { label: conversation.is_pinned ? "Unpin" : "Pin", icon: <Pin size={15} />, onClick: () => void updateItem(`/conversations/${conversation.id}`, { is_pinned: !conversation.is_pinned }) },
                                      { label: "Rename", icon: <Pencil size={15} />, onClick: () => promptRename("chat", conversation.title, (title) => void updateItem(`/conversations/${conversation.id}`, { title })) },
                                      { label: conversation.is_archived ? "Restore" : "Archive", icon: <Archive size={15} />, onClick: () => void updateItem(`/conversations/${conversation.id}`, { is_archived: !conversation.is_archived }) },
                                      { label: "Download", icon: <Download size={15} />, onClick: () => void handleDownloadConversation(conversation) },
                                      { label: "Delete", icon: <Trash2 size={15} />, danger: true, onClick: () => void handleDeleteConversation(conversation) },
                                    ]}
                                  />
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                    {!folder?.loading && !folder?.error && folder?.items.length === 0 && (
                      <small className="folder-tree-note">No files yet</small>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </nav>
        </div>

        <div className="sidebottom">
          <details className="sidebar-more">
            <summary><MoreVertical size={17} /> More</summary>
            <div className="sidebar-more-content">
              <div className="workspace-label"><ShieldCheck size={16} /> Private workspace</div>
              <button type="button" onClick={() => { setActivePage("upcoming"); setIsMobileSidebarOpen(false); }}>
                <CalendarDays size={17} /> Upcoming dates
              </button>
              <button type="button" onClick={() => { setActivePage("tools"); setIsMobileSidebarOpen(false); }}>
                <Briefcase size={17} /> Business tools
              </button>
              <button type="button" onClick={() => { setActivePage("schools"); setIsMobileSidebarOpen(false); }}>
                <BookOpen size={17} /> School tools
              </button>
              <button type="button" onClick={() => { setActivePage("legal"); setIsMobileSidebarOpen(false); }}>
                <Briefcase size={17} /> Legal tools
              </button>
              <button type="button" onClick={() => { setActivePage("billing"); setIsMobileSidebarOpen(false); }}>
                <CreditCard size={17} /> Plan &amp; billing
              </button>
              <button type="button" onClick={() => { setActivePage("settings"); setIsMobileSidebarOpen(false); }}>
                <SettingsIcon size={17} /> Account settings
              </button>
              <button type="button" onClick={() => { setInitialFinderQuery(null); setIsFinderOpen(true); setIsMobileSidebarOpen(false); }}>
                <Search size={17} /> Find files or chats
              </button>
              <button type="button" onClick={() => { handleNewChat(); setIsMobileSidebarOpen(false); }} disabled={isBusy || !hasValidChatScope}>
                <Plus size={17} /> New chat
              </button>
              {conversationId && messages.length > 0 && (
                <button type="button" onClick={() => {
                  const currentConversation = conversationHistory.find((item) => item.id === conversationId);
                  const exportKnowledgeBaseId = currentConversation?.knowledge_base_id ?? selectedKnowledgeBaseId;
                  if (conversationId && exportKnowledgeBaseId) void recordOrganizationExport("conversation", conversationId, exportKnowledgeBaseId).catch((error) => setErrorMessage(getErrorMessage(error)));
                  void downloadConversationPdf(currentConversation?.title ?? "DocuMind conversation", messages).catch((error) => setErrorMessage(getErrorMessage(error)));
                  setIsMobileSidebarOpen(false);
                }}>
                  <Download size={17} /> Download this chat
                </button>
              )}
              <button type="button" onClick={() => { help.openHelpCenter(); setIsMobileSidebarOpen(false); }}>Help Center</button>
              {userProfile?.is_superuser && (
                <button type="button" onClick={() => { setActivePage("admin"); setIsMobileSidebarOpen(false); }}>
                  <ShieldCheck size={17} /> Admin console
                </button>
              )}
              <button type="button" onClick={handleLogout}>
                <LogOut size={17} /> Sign out
              </button>
              <div className="sidebar-policy-links">
                <a href="/policies/terms-of-service">Terms</a>
                <a href="/policies/privacy-policy">Privacy</a>
                <a href="/policies/cookies-local-storage">Cookies</a>
                <a href="/policies/ai-accuracy">AI accuracy</a>
                <a href="/policies/billing-refunds">Billing &amp; refunds</a>
                <a href="/policies/data-rights-deletion">Data rights</a>
                <a href="/policies">All policies</a>
                <a href="/policies/complaints-contact">Contact</a>
              </div>
            </div>
          </details>
        </div>
      </aside>

      {!isDesktopSidebarCollapsed && <div
        className="workspace-resizer"
        role="separator"
        aria-label="Resize folder sidebar and chat area"
        aria-orientation="vertical"
        aria-valuemin={260}
        aria-valuemax={sidebarWidthLimit()}
        aria-valuenow={sidebarWidth}
        tabIndex={0}
        title="Drag to resize the folder sidebar"
        onPointerDown={(event) => { event.currentTarget.setPointerCapture(event.pointerId); }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            setSidebarWidth(Math.max(260, Math.min(sidebarWidthLimit(), event.clientX)));
          }
        }}
        onPointerUp={(event) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId); }}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") setSidebarWidth((width) => Math.max(260, width - 20));
          if (event.key === "ArrowRight") setSidebarWidth((width) => Math.min(sidebarWidthLimit(), width + 20));
        }}
      />}

      <main>
        <section className="chat">
          <div className="chat-heading">
            <button
              className="sidebar-toggle-button"
              type="button"
              aria-label="Show folder sidebar"
              aria-expanded={!isDesktopSidebarCollapsed}
              aria-controls="workspace-sidebar"
              title="Show folder sidebar"
              onClick={() => setIsDesktopSidebarCollapsed(false)}
            ><Menu size={18} /></button>
            <button className="take-notes-button" type="button" onClick={openMeetingNotes}>
              <FileText size={16} />
              <span>Take notes</span>
            </button>
            <div>
              <h2>{chatScope === "library" ? libraryDocumentTitle || "Kenyan public documents" : chatScope === "folder_library" ? selectedKnowledgeBase?.name ?? "Folder + public documents" : chatScope === "document_library" ? `${selectedDocument?.original_filename ?? "This file"} + Kenyan Constitution` : chatScope === "folder" ? selectedKnowledgeBase?.name ?? "Your files" : selectedDocument?.original_filename ?? selectedKnowledgeBase?.name ?? "Your files"}</h2>
            </div>
          </div>

          {(chatScope === "library" || chatScope === "folder_library") && <div className="legal-library-banner" role="note">Information only. Not legal or tax advice. Check the official source.</div>}

          {errorMessage && (
            <div className="error banner" role="alert">
              {errorMessage}
              <button aria-label="Dismiss error" onClick={() => setErrorMessage("")}><X size={16} /></button>
            </div>
          )}

          <div className="messages">
            {messages.length === 0 && !conversationId && chatScope === "folder" && !selectedDocumentId && (
              <div className="chat-welcome">
                <h2>Hi {(userProfile?.full_name ?? "").trim().split(/\s+/)[0] || "there"},</h2>
                <p>
                  Tell me what's on your mind. {selectedKnowledgeBase
                    ? <>Ask a question across <strong>{selectedKnowledgeBase.name}</strong> or select a file to focus on. You can request a summary, create a quick quiz, or explore any topic.</>
                    : <>Select a file or folder to get started. Then ask for a summary, create a quick quiz, or anything else about your document.</>}
                </p>
              </div>
            )}
            {messages.map((message, index) => (
              <div key={message.client_id ?? message.message_id ?? index} className={`bubble ${message.role}${message.is_error ? " chat-answer-error" : ""}`}>
                {message.role === "user" && message.actor_name && <small className="message-actor">{message.actor_name}</small>}
                {message.shared_question && <p className="shared-answer-question"><strong>{message.actor_name ?? "A reader"} shared this question:</strong> {message.shared_question}</p>}
                {message.role === "assistant"
                  ? message.content
                    ? <AssistantMessage content={message.content} />
                    : message.is_streaming ? <span className="muted">Thinking…</span> : null
                  : <div>{message.content}</div>}
                {message.role === "assistant" && !message.is_error && (
                  <>
                  <div
                    className={`answer-confidence ${message.confidence_label?.toLowerCase().replaceAll(" ", "-") ?? ""}`}
                    title="This describes how closely retrieved passages relate to your question. It is not a score for answer correctness."
                    aria-label={`${sourceMatchDescription(message.confidence_label, message.confidence_score)}. This describes source relevance, not answer correctness.`}
                  >
                    {sourceMatchDescription(message.confidence_label, message.confidence_score)}
                  </div>
                  {activeReadingSession?.documentId === selectedDocumentId && chatScope === "document" && message.question && message.message_id && <div className="answer-share-action">
                    <button type="button" disabled={sharingAnswerId === message.message_id || message.shared_with_readers} onClick={() => void shareAnswerWithReaders(message)}>
                      {message.shared_with_readers ? "Shared with readers" : sharingAnswerId === message.message_id ? "Sharing…" : "Share answer with readers"}
                    </button>
                  </div>}
                  {message.message_id && <div className="answer-feedback" aria-label="Answer feedback">
                    <button type="button" aria-pressed={message.feedback_status === "up"} title="Helpful answer" onClick={() => void submitAnswerFeedback(message, "up")}><ThumbsUp size={14} /> Helpful</button>
                    <button type="button" aria-pressed={message.feedback_status === "down"} title="Not helpful" onClick={() => void submitAnswerFeedback(message, "down")}><ThumbsDown size={14} /> Not helpful</button>
                    <button type="button" aria-pressed={message.feedback_status === "report"} title="Report a wrong answer" onClick={() => void submitAnswerFeedback(message, "report")}><Flag size={14} /> Report a wrong answer</button>
                    {message.feedback_status && <span role="status">Feedback saved</span>}
                  </div>}
                  <button
                    className="answer-print"
                    type="button"
                    title="Download this answer as PDF"
                    onClick={() => {
                      const currentConversation = conversationHistory.find((item) => item.id === conversationId);
                      const exportKnowledgeBaseId = currentConversation?.knowledge_base_id ?? selectedKnowledgeBaseId;
                      if (conversationId && exportKnowledgeBaseId) void recordOrganizationExport("conversation", conversationId, exportKnowledgeBaseId).catch((error) => setErrorMessage(getErrorMessage(error)));
                      void downloadAnswerPdf(message, currentConversation?.title ?? "DocuMind teaching notes").catch((error) => setErrorMessage(getErrorMessage(error)));
                    }}
                  ><Download size={14} /> Download PDF</button>
                  </>
                )}
                {message.role === "assistant" && message.is_error && message.retry_payload && message.client_id && (
                  <div className="chat-retry-action">
                    <button
                      type="button"
                      disabled={isBusy}
                      aria-label={retryingMessageId === message.client_id ? "Retrying answer" : "Retry answer"}
                      title={retryingMessageId === message.client_id ? "Retrying answer" : "Retry answer"}
                      onClick={() => retryChatMessage(message)}
                    >
                      <RefreshCw size={15} className={retryingMessageId === message.client_id ? "retrying-icon" : ""} />
                      <span>{retryingMessageId === message.client_id ? "Retrying…" : "Retry answer"}</span>
                    </button>
                  </div>
                )}
                {message.sources && message.sources.length > 0 && (
                  <div className="sources">
                    <div className="help-section-heading"><strong>{chatScope === "folder" || chatScope === "folder_library" ? `Sources from ${new Set(message.sources.filter((source) => source.source_type === "library" ? true : !!source.document_id).map((source) => source.filename)).size} documents` : "Sources"}</strong></div>
                    {message.sources.map((source, sourceIndex) => (
                      <div className="source" key={`${source.document_id ?? source.filename}-${sourceIndex}`}>
                        <span className="source-title">
                          [{sourceIndex + 1}] {source.filename}{source.section_title ? ` · ${source.section_title}` : ""}{source.page_number != null ? ` · page ${source.page_number}` : ""}{source.version_label ? ` · ${source.version_label}` : ""}
                        </span>
                        {source.source_url && <a className="library-source-link" href={source.source_url} target="_blank" rel="noreferrer">Open official source</a>}
                        <p>{source.excerpt}</p>
                      </div>
                    ))}
                  </div>
                )}
                {message.role === "assistant" && !message.is_error && chatScope === "folder" && (!message.sources || message.sources.length === 0) && <div className="sources"><div className="help-section-heading"><strong>Sources from 0 documents</strong></div></div>}
              </div>
            ))}
            {isBusy && <div className="muted" role="status" aria-live="polite">{busyMessage}</div>}
            <div ref={messagesEndRef} />
          </div>

              {selectedKnowledgeBase && <div className="chat-scope-row">
            <div className="chat-scope-toggle" role="group" aria-label="Chat search scope" onKeyDown={(event) => {
              if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
              const scopes: typeof chatScope[] = selectedDocument ? ["document", "folder", "folder_library"] : ["folder", "folder_library"];
              const currentIndex = Math.max(0, scopes.indexOf(chatScope));
              const nextScope = event.key === "ArrowRight"
                ? scopes[(currentIndex + 1) % scopes.length]
                : scopes[(currentIndex + scopes.length - 1) % scopes.length];
              if (nextScope === "document" && !selectedDocument) return;
              event.preventDefault();
              if (nextScope !== chatScope && !isBusy) { clearCurrentConversation(); setChatScope(nextScope); }
              event.currentTarget.querySelector<HTMLButtonElement>(`[data-chat-scope="${nextScope}"]`)?.focus();
            }}>
              <button data-chat-scope="document" type="button" className={chatScope === "document" ? "active" : ""} aria-pressed={chatScope === "document"} disabled={!selectedDocument || isBusy} onClick={() => { if (chatScope !== "document") { clearCurrentConversation(); setChatScope("document"); } }}>This file</button>
              <button data-chat-scope="folder" type="button" className={chatScope === "folder" ? "active" : ""} aria-pressed={chatScope === "folder"} disabled={isBusy} onClick={() => { if (chatScope !== "folder") { clearCurrentConversation(); setChatScope("folder"); } }}>This folder</button>
              {selectedKnowledgeBase && <button data-chat-scope="folder_library" type="button" className={chatScope === "folder_library" ? "active" : ""} aria-pressed={chatScope === "folder_library"} disabled={isBusy} onClick={() => { if (chatScope !== "folder_library") { clearCurrentConversation(); setChatScope("folder_library"); } }}>Folder + public docs</button>}
            </div>
            {!!selectedKnowledgeBase.organization_id && <label className="conversation-visibility">Conversation
              <select value={conversationVisibility} onChange={(event) => void changeConversationVisibility(event.target.value as "private" | "shared")} disabled={isBusy}>
                <option value="private">Private to me</option><option value="shared">Shared with organization</option>
              </select>
            </label>}
          </div>}

          <form className="composer" onSubmit={handleSendQuestion}>
            <input
              ref={questionInputRef}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder={chatScope === "library" ? libraryDocumentId ? `Ask about ${libraryDocumentTitle || "this public document"}…` : "Ask about public documents…" : chatScope === "document_library" ? "Compare this file with the Kenyan Constitution…" : chatScope === "folder_library" ? "Ask about this folder and public documents…" : chatScope === "folder" && selectedKnowledgeBase ? "Ask a question across this folder…" : selectedDocumentId ? "Ask a question about the selected file…" : "Choose a file or folder to start a chat…"}
              disabled={isBusy}
            />
            <button disabled={isBusy || !question.trim() || !hasValidChatScope} aria-label="Send question">
              <Send size={19} />
            </button>
          </form>
        </section>
      </main>

      {isMeetingNotesOpen && (
        <div
          className="meeting-notes-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !isOrganizingNotes && !isSavingMeetingNotes) {
              setIsMeetingNotesOpen(false);
            }
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape" && !isOrganizingNotes && !isSavingMeetingNotes) {
              setIsMeetingNotesOpen(false);
            }
          }}
        >
          <section className="meeting-notes-panel" role="dialog" aria-modal="true" aria-labelledby="meeting-notes-title">
            <header className="meeting-notes-heading">
              <div>
                <h2 id="meeting-notes-title">Meeting notes</h2>
                <p>Capture the discussion as it happens. Your draft stays here until you save it to a folder.</p>
              </div>
              <button
                className="icon-button"
                type="button"
                aria-label="Close meeting notes"
                disabled={isOrganizingNotes || isSavingMeetingNotes}
                onClick={() => setIsMeetingNotesOpen(false)}
              ><X size={19} /></button>
            </header>

            {meetingNotesSavedMessage ? (
              <div className="meeting-notes-saved" role="status">
                <Save size={20} />
                <p>{meetingNotesSavedMessage}</p>
                <button type="button" className="admin-primary" onClick={() => setIsMeetingNotesOpen(false)}>Done</button>
              </div>
            ) : isChoosingNotesFolder ? (
              <div className="meeting-notes-folder-choice">
                <label htmlFor="meeting-notes-folder">Choose where to save your notes</label>
                <select
                  id="meeting-notes-folder"
                  value={meetingNotesFolderId}
                  onChange={(event) => setMeetingNotesFolderId(event.target.value)}
                  disabled={isSavingMeetingNotes || meetingNotesFolders.length === 0}
                >
                  <option value="">Select a folder</option>
                  {meetingNotesFolders.map((folder) => {
                    const organizationName = folder.organization_id
                      ? organizations.find((organization) => organization.id === folder.organization_id)?.name
                      : null;
                    return (
                      <option key={folder.id} value={folder.id}>
                        {organizationName ? `${organizationName} · ${folder.name}` : folder.name}
                      </option>
                    );
                  })}
                </select>
                {meetingNotesFolders.length === 0 && (
                  <p>No folders are available for saving. Create a folder or ask an organization member for upload access.</p>
                )}
                <div className="meeting-notes-actions">
                  <button type="button" className="meeting-notes-secondary" onClick={() => setIsChoosingNotesFolder(false)} disabled={isSavingMeetingNotes}>Back</button>
                  <button
                    type="button"
                    className="meeting-notes-primary"
                    onClick={() => void saveMeetingNotes()}
                    disabled={isSavingMeetingNotes || !meetingNotesFolderId}
                  ><Save size={16} /> {isSavingMeetingNotes ? "Saving notes…" : "Save to folder"}</button>
                </div>
              </div>
            ) : (
              <>
                <label className="meeting-notes-editor">
                  <span>Your notes</span>
                  <textarea
                    value={meetingNotes}
                    onChange={(event) => {
                      setMeetingNotes(event.target.value);
                      setMeetingNotesOrganized(false);
                      setMeetingNotesError("");
                    }}
                    maxLength={MEETING_NOTES_MAX_CHARS}
                    placeholder="Write down topics, decisions, action items, names, and dates…"
                    disabled={isOrganizingNotes || isSavingMeetingNotes}
                  />
                </label>
                <div className="meeting-notes-meta">
                  <span>{meetingNotes.length.toLocaleString()} / {MEETING_NOTES_MAX_CHARS.toLocaleString()} characters</span>
                  {meetingNotesOrganized && <span role="status">Organized by AI — review before saving.</span>}
                </div>
                <p className="meeting-notes-disclosure">
                  Notes are sent to AI only when you choose “Use AI to organize.” Review names, decisions, and action items before saving.
                </p>
                <div className="meeting-notes-actions">
                  <button
                    type="button"
                    className="meeting-notes-secondary"
                    onClick={() => void handleOrganizeMeetingNotes()}
                    disabled={isOrganizingNotes || isSavingMeetingNotes || !meetingNotes.trim()}
                  ><Sparkles size={16} /> {isOrganizingNotes ? "Organizing…" : "Use AI to organize"}</button>
                  <button
                    type="button"
                    className="meeting-notes-primary"
                    onClick={chooseMeetingNotesFolder}
                    disabled={isOrganizingNotes || isSavingMeetingNotes || !meetingNotes.trim()}
                  ><Save size={16} /> Save notes</button>
                </div>
              </>
            )}
            {meetingNotesError && <p className="meeting-notes-error" role="alert">{meetingNotesError}</p>}
          </section>
        </div>
      )}

      {isImportantDatesOpen && selectedDocument?.status === "ready" && (
        <div className="important-dates-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setIsImportantDatesOpen(false); }} onKeyDown={(event) => { if (event.key === "Escape") setIsImportantDatesOpen(false); }}>
          <section className="important-dates-panel" role="dialog" aria-modal="true" aria-labelledby="important-dates-panel-title">
            <header className="important-dates-panel-heading">
              <div><h2 id="important-dates-panel-title">Dates in this file</h2><p>{selectedDocument.original_filename}</p></div>
              <button className="icon-button" type="button" aria-label="Close important dates" onClick={() => setIsImportantDatesOpen(false)}><X size={19} /></button>
            </header>
            <div className="important-dates-panel-content">
              <Suspense fallback={<div className="important-dates-loading" role="status">Loading important dates…</div>}>
                <ImportantDates token={token} documentId={selectedDocument.id} />
              </Suspense>
            </div>
          </section>
        </div>
      )}

      {isHelpPanelOpen && (
        <div className="help-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setIsHelpPanelOpen(false); }}>
          <section className="help-panel" role="dialog" aria-modal="true" aria-labelledby="help-title">
            <div className="help-panel-heading">
              <div>
                <div className="help-section-heading"><h2 id="help-title">Help with your documents</h2><HelpLink helpId="help.assistant"/></div>
                <p>Turn your files into clear, useful work.</p>
              </div>
              <button className="icon-button" type="button" aria-label="Close help" onClick={() => setIsHelpPanelOpen(false)}><X size={19} /></button>
            </div>
            <div className="help-panel-content">
              <h3>Ask how to use the app</h3>
              <form className="guide-question-form" onSubmit={(event) => void askGuideQuestion(event)}>
                <input value={guideQuestion} onChange={(event) => setGuideQuestion(event.target.value)} placeholder="For example: what is a team?" maxLength={1500} />
                <button type="submit" className="admin-primary" disabled={guideBusy || guideQuestion.trim().length < 2}>{guideBusy ? "Thinking…" : "Ask"}</button>
              </form>
              {guideError && <p className="admin-error" role="alert">{guideError}</p>}
              {guideBusy && <p role="status">Reading the user guide…</p>}
              {guideAnswer && <div className="guide-answer" aria-live="polite"><AssistantMessage content={guideAnswer} /><small>Based on the <a href="/user-guide.md" target="_blank" rel="noreferrer">DocuMind user guide</a>.</small></div>}
              <p><a className="guide-manual-link" href="/user-guide.md" target="_blank" rel="noreferrer">Read the full user guide</a></p>
              <h3>Try an example</h3>
              {examplePrompts.map((example) => (
                <button className="help-example" key={example.label} type="button" onClick={() => chooseExamplePrompt(example.prompt)}>
                  <strong>{example.label}</strong>
                  <span>{example.prompt}</span>
                </button>
              ))}
              <div className="help-note">
                <strong>Your work is saved</strong>
                <p>Each question and answer is stored in Chat History for this folder. Select a past chat to reopen it, or download the full exchange and cited sources as a PDF.</p>
              </div>
            </div>
          </section>
        </div>
      )}

      {isUploadPanelOpen && (
        <div className="upload-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !isBusy) setIsUploadPanelOpen(false); }}>
          <section className="upload-panel" role="dialog" aria-modal="true" aria-labelledby="upload-title">
            <div className="upload-panel-heading">
              <div>
                <div className="help-section-heading"><h2 id="upload-title">Files in {selectedKnowledgeBase?.name ?? "this folder"}</h2><HelpLink helpId="workspace.document-status"/></div>
                <p>PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG, PNG, or HEIC · up to 10 files, {uploadLimitMb} MB each</p>
              </div>
              <button className="icon-button" aria-label="Close uploads" onClick={() => setIsUploadPanelOpen(false)} disabled={isBusy}><X /></button>
            </div>
            {selectedKnowledgeBase?.is_sensitive && <p className="sensitive-upload-warning" role="alert"><strong>Private folder.</strong> When you ask a question, file text may be sent to our AI service. Only add private files if your team allows this.</p>}
            <p className="policy-context-link"><a href="/policies/acceptable-use">Read the Acceptable Use Policy</a></p>
            <label className={`upload ${isBusy ? "disabled" : ""}`}>
              <Upload size={21} />
              <strong>{isBusy ? busyMessage : "Choose files to upload"}</strong>
              <small>Files upload directly to secure storage and are prepared in the background. Each selected file stays separate. Scanned PDFs and photos may take longer to read.</small>
              <input ref={uploadInputRef} type="file" accept=".pdf,.txt,.md,.csv,.json,.html,.docx,.pptx,.xlsx,.jpg,.jpeg,.png,.heic" multiple onChange={handleUpload} disabled={isBusy} />
            </label>
            <div className="photo-upload-actions">
              <button type="button" onClick={() => photoInputRef.current?.click()} disabled={isBusy}>Select photos</button>
              <button type="button" className="take-photo-action" onClick={() => cameraInputRef.current?.click()} disabled={isBusy}>Take photo</button>
              <input ref={photoInputRef} className="visually-hidden" type="file" accept="image/jpeg,image/png,.heic" multiple onChange={handleUpload} disabled={isBusy} aria-label="Select several photos" />
              <input ref={cameraInputRef} className="visually-hidden" type="file" accept="image/jpeg,image/png,image/heic" capture="environment" multiple onChange={handleUpload} disabled={isBusy} aria-label="Take photos with your camera" />
            </div>
            {uploadProgress != null && isBusy && <div className="upload-progress" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={uploadProgress}><div style={{ width: `${uploadProgress}%` }} /><span>{uploadProgress}% sent</span></div>}
            {uploadError && <div className="error banner upload-error" role="alert"><span>{uploadError}</span><button className="upload-try-another" type="button" disabled={isBusy} onClick={() => { if (uploadInputRef.current) uploadInputRef.current.value = ""; uploadInputRef.current?.click(); }}>Delete and try another file</button></div>}
            {uploadSuccess && <div className="success banner upload-success" role="status">{uploadSuccess}</div>}
            {selectedFolderDocumentsError && <div className="error banner" role="alert">Could not load this folder's files: {selectedFolderDocumentsError}</div>}
            <div className="filelist upload-filelist">
              {documents.map((document) => (
                <div className={`file ${document.status === "failed" ? "file-failed" : ""}`} key={document.id}>
                  <FileText className="upload-file-icon" size={20} aria-hidden="true" />
                  <div>
                    <strong title={document.original_filename}>{document.original_filename}</strong>
                    <small>{document.status === "pending" || document.status === "processing" ? "Getting file ready…" : document.status === "ready" ? "Ready" : document.status === "failed" ? "Could not prepare file" : "Waiting"} · {document.chunk_count} text sections · {(document.file_size_bytes / 1024).toFixed(0)} KB</small>
                    {(document.status === "pending" || document.status === "processing") && document.processing_error && <small className="document-retry-note" role="status">A retry is scheduled: {friendlyProcessingError(document.processing_error)}</small>}
                    {document.status === "ready" && document.low_ocr_confidence && <small className="ocr-quality-warning" role="status">This scan may be hard to read{document.ocr_confidence !== null ? ` (${Math.round(document.ocr_confidence)}% clear)` : ""}. Some text may be unclear.</small>}
                    {document.status === "failed" && <small className="error document-error">{friendlyProcessingError(document.processing_error)}</small>}
                    {(document.status === "pending" || document.status === "processing") && document.processing_error && <small className="document-retry-note" role="status">A retry is scheduled: {friendlyProcessingError(document.processing_error)}</small>}
                  </div>
                  {document.status === "failed" ? (
                    <button className="failed-upload-action" type="button" onClick={() => handleDeleteDocument(selectedKnowledgeBaseId, document)} aria-label={`Delete ${document.original_filename} and try another file`}>Delete and try another file</button>
                  ) : (
                    <button type="button" onClick={() => handleDeleteDocument(selectedKnowledgeBaseId, document)} title="Delete file" aria-label={`Delete ${document.original_filename}`}><Trash2 size={16} /></button>
                  )}
                </div>
              ))}
              {documents.length === 0 && selectedFolderDocumentsLoading && <p className="muted" role="status">Loading files…</p>}
              {documents.length === 0 && !selectedFolderDocumentsLoading && !selectedFolderDocumentsError && <p className="muted">No files in this folder yet.</p>}
            </div>
          </section>
        </div>
      )}

      {deleteDialog && (
        <div className="delete-confirm-backdrop">
          <section className="delete-confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="delete-confirm-title" aria-describedby="delete-confirm-description">
            <div className="help-section-heading"><h2 id="delete-confirm-title">Delete {deleteDialog.target.kind === "document" ? "document" : "folder"}?</h2><HelpLink helpId="workspace.delete-confirmation"/></div>
            <p className="delete-confirm-item">{deleteDialog.target.kind === "document" ? deleteDialog.target.document.original_filename : deleteDialog.target.knowledgeBase.name}</p>
            <p id="delete-confirm-description">
              {deleteDialog.loading
                ? "Checking saved conversations before you delete…"
                : deleteDialog.target.kind === "document"
                  ? `This document has ${deleteDialog.conversations?.length ?? 0} saved conversation${deleteDialog.conversations?.length === 1 ? "" : "s"}. Deleting it will permanently delete those conversations.`
                  : `This folder contains ${deleteDialog.documentCount ?? 0} document${deleteDialog.documentCount === 1 ? "" : "s"} and ${deleteDialog.conversations?.length ?? 0} saved conversation${deleteDialog.conversations?.length === 1 ? "" : "s"}. Deleting it will permanently delete its files and conversations.`}
            </p>
            {deleteDialog.loading && <p className="delete-confirm-loading" role="status">Please wait while the history count is checked.</p>}
            {deleteDialog.error && <div className="error delete-confirm-error" role="alert"><span>{deleteDialog.error}</span>
              {!deleteDialog.deleting && <button type="button" className="delete-confirm-retry" onClick={() => void openDeleteConfirmation(deleteDialog.target, true)}>Retry</button>}
            </div>}
            <div className="delete-confirm-actions">
              <button type="button" className="delete-confirm-cancel" autoFocus onClick={() => setDeleteDialog(null)} disabled={deleteDialog.deleting}>Cancel</button>
              <button type="button" className="delete-confirm-download" onClick={() => void confirmDeleteWithHistory(true)} disabled={deleteDialog.loading || deleteDialog.deleting || !!deleteDialog.error || !deleteDialog.conversations?.length} title={!deleteDialog.loading && !deleteDialog.conversations?.length ? "There are no conversations to download." : undefined}>
                {deleteDialog.deleting ? "Working…" : "Download conversations as PDF then delete"}
              </button>
              <button type="button" className="delete-confirm-anyway" onClick={() => void confirmDeleteWithHistory(false)} disabled={deleteDialog.loading || deleteDialog.deleting || !!deleteDialog.error}>
                {deleteDialog.deleting ? "Deleting…" : "Delete anyway"}
              </button>
            </div>
          </section>
        </div>
      )}
      {readingDocument && <Suspense fallback={<div className="app-loading" role="status">Opening document reader…</div>}><DocumentReader
        documentId={readingDocument.id}
        title={readingDocument.original_filename}
        pageCount={readingDocument.page_count}
        shared={!!readingDocument.shared}
        onClose={() => setReadingDocument(null)}
        onAskAI={(readingSessionId) => {
          const knowledgeBaseId = readingDocument.shared ? selectedKnowledgeBaseId : readingDocument.knowledge_base_id ?? selectedKnowledgeBaseId;
          setReadingDocument(null);
          if (knowledgeBaseId) {
            const opened = handleSelectDocument(knowledgeBaseId, readingDocument.id);
            if (opened && readingSessionId) setActiveReadingSession({ id: readingSessionId, documentId: readingDocument.id });
          }
          else setErrorMessage("Select the folder containing this document before opening its AI chat.");
          setActivePage("workspace");
        }}
        onCompareConstitution={() => {
          setReadingDocument(null);
          void compareWithConstitution(readingDocument.id);
        }}
      /></Suspense>}
      {isFinderOpen && <WorkspaceFinder
        token={token}
        initialQuery={initialFinderQuery}
        onClose={closeFinder}
        onOpenFile={openFoundFile}
        onOpenPublicDocument={openFoundPublicDocument}
        onOpenChat={openFoundChat}
      />}
    </div>
  );
}
