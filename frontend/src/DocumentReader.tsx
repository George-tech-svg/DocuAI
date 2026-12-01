import { FormEvent, UIEvent, useEffect, useRef, useState } from "react";
import { ArrowRight, BookOpen, Check, ChevronLeft, ChevronRight, LoaderCircle, Maximize, Minimize, Share2, Sparkles, X, ZoomIn, ZoomOut } from "lucide-react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import type { EventBus as PDFEventBus, PDFViewer } from "pdfjs-dist/web/pdf_viewer.mjs";
import { API_BASE_URL, getErrorMessage, request } from "./api";
import { getDocument, pdfViewerModulePromise } from "./pdfRuntime";
import AssistantMessage from "./AssistantMessage";
import type { ReadingSession, SharedReadingAnswer } from "./types";
import "pdfjs-dist/web/pdf_viewer.css";

type ReaderTextPage = { page_number: number; label: string; content: string };

async function fetchFile(path: string) {
  const response = await fetch(`${API_BASE_URL}${path}`, { credentials: "include" });
  if (!response.ok) {
    let message = `Could not open this document (${response.status}).`;
    try {
      const body = await response.json() as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
    } catch { /* The file server did not return JSON. */ }
    throw new Error(message);
  }
  return response.blob();
}

export default function DocumentReader({
  documentId,
  title,
  pageCount: initialPageCount,
  isLibrary = false,
  shared = false,
  onClose,
  onAskAI,
  onCompareConstitution,
}: {
  documentId: string;
  title: string;
  pageCount: number | null;
  isLibrary?: boolean;
  shared?: boolean;
  onClose: () => void;
  onAskAI: (readingSessionId?: string) => void;
  onCompareConstitution?: () => void;
}) {
  const [kind, setKind] = useState<"loading" | "pdf" | "image" | "text" | "unsupported">("loading");
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [textContent, setTextContent] = useState("");
  const [textPages, setTextPages] = useState<ReaderTextPage[]>([]);
  const [textMode, setTextMode] = useState<"original" | "extracted">("original");
  const [downloadUrl, setDownloadUrl] = useState("");
  const [pageCount, setPageCount] = useState(initialPageCount ?? 1);
  const [pageNumber, setPageNumber] = useState(1);
  const [pageInput, setPageInput] = useState("1");
  const [session, setSession] = useState<ReadingSession | null>(null);
  const [sharedAnswers, setSharedAnswers] = useState<SharedReadingAnswer[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shareEmail, setShareEmail] = useState("");
  const [grantReadingControl, setGrantReadingControl] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [shareMessage, setShareMessage] = useState("");
  const [syncMessage, setSyncMessage] = useState("");
  const [zoomPercent, setZoomPercent] = useState(100);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const stageRef = useRef<HTMLDivElement>(null);
  const pdfContainerRef = useRef<HTMLDivElement>(null);
  const viewerElementRef = useRef<HTMLDivElement>(null);
  const readerRef = useRef<HTMLElement>(null);
  const pdfViewerRef = useRef<PDFViewer | null>(null);
  const sessionRef = useRef(session);
  const programmaticPageChangeRef = useRef(false);
  const pageWriteTimerRef = useRef<number | null>(null);
  sessionRef.current = session;
  const filePath = isLibrary
    ? `/library/documents/${documentId}/file`
    : `/documents/${documentId}/file`;

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    let loadingTask: ReturnType<typeof getDocument> | undefined;
    void (async () => {
      setBusy(true);
      setError("");
      try {
        const suffix = title.toLowerCase().split(".").pop() ?? "";
        if (!isLibrary && ["pptx", "xlsx"].includes(suffix)) {
          const extracted = await request<{ pages: { page_number: number; content: string }[] }>(`/documents/${documentId}/reader-text`);
          if (cancelled) return;
          const pages = extracted.pages.map((page, index) => {
            const label = suffix === "pptx" ? "Slide" : "Sheet";
            return { ...page, page_number: page.page_number || index + 1, label };
          });
          setTextPages(pages);
          setTextMode("extracted");
          setPageCount(extracted.pages.length || initialPageCount || 1);
          setKind("text");
        } else {
          const blob = await fetchFile(filePath);
          objectUrl = URL.createObjectURL(blob);
          if (cancelled) return;
          setDownloadUrl(objectUrl);
          if (blob.type === "application/pdf" || suffix === "pdf") {
            loadingTask = getDocument({ data: new Uint8Array(await blob.arrayBuffer()) });
            const loadedPdf = await loadingTask.promise;
            if (cancelled) return;
            setPdf(loadedPdf);
            setPageCount(loadedPdf.numPages);
            setKind("pdf");
          } else if (blob.type.startsWith("image/") || ["png", "jpg", "jpeg", "webp", "gif"].includes(suffix)) {
            setImageUrl(objectUrl);
            setPageCount(1);
            setKind("image");
          } else if (suffix === "docx") {
            const mammoth = await import("mammoth");
            const result = await mammoth.extractRawText({ arrayBuffer: await blob.arrayBuffer() });
            if (cancelled) return;
            setTextContent(result.value);
            setTextPages([]);
            setTextMode("original");
            setPageCount(initialPageCount ?? 1);
            setKind("text");
          } else if (blob.type.startsWith("text/") || ["txt", "md", "csv", "json", "html"].includes(suffix)) {
            setTextContent(await blob.text());
            setTextPages([]);
            setTextMode("original");
            setPageCount(initialPageCount ?? 1);
            setKind("text");
          } else {
            setKind("unsupported");
          }
        }
        if (!isLibrary) {
          const active = await request<ReadingSession>(`/documents/${documentId}/reading-session`, "", { method: "POST" });
          if (!cancelled) {
            setSession(active);
            setPageNumber(active.page_number);
            setPageInput(String(active.page_number));
          }
        }
      } catch (loadError) {
        if (!cancelled) setError(getErrorMessage(loadError));
      } finally {
        if (!cancelled) setBusy(false);
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      void loadingTask?.destroy();
    };
  }, [documentId, filePath, initialPageCount, isLibrary, title]);

  useEffect(() => {
    if (!pdf || kind !== "pdf" || !pdfContainerRef.current || !viewerElementRef.current) return;
    const container = pdfContainerRef.current;
    const viewerElement = viewerElementRef.current;
    let eventBus: PDFEventBus | null = null;
    let viewer: PDFViewer | null = null;
    let cancelled = false;
    const onPageChanging = (event: { pageNumber?: number }) => {
      if (!event.pageNumber) return;
      setPageNumber(event.pageNumber);
      setPageInput(String(event.pageNumber));
      const activeSession = sessionRef.current;
      if (!activeSession?.can_control || programmaticPageChangeRef.current) return;
      if (pageWriteTimerRef.current !== null) window.clearTimeout(pageWriteTimerRef.current);
      pageWriteTimerRef.current = window.setTimeout(() => {
        pageWriteTimerRef.current = null;
        void request(`/reading-sessions/${activeSession.id}`, "", {
          method: "PATCH",
          body: JSON.stringify({ page_number: event.pageNumber }),
        }).catch((updateError: unknown) => setSyncMessage(getErrorMessage(updateError)));
      }, 350);
    };
    void pdfViewerModulePromise.then(({ EventBus, PDFViewer: PDFViewerConstructor }) => {
      if (cancelled) return;
      try {
        eventBus = new EventBus();
        viewer = new PDFViewerConstructor({
          container,
          viewer: viewerElement,
          eventBus,
          textLayerMode: 2,
          maxCanvasPixels: 16_000_000,
        });
        eventBus.on("pagechanging", onPageChanging);
        viewer.setDocument(pdf);
        viewer.currentScaleValue = "page-width";
        pdfViewerRef.current = viewer;
      } catch (renderError) {
        eventBus?.off("pagechanging", onPageChanging);
        viewer?.cleanup();
        pdfViewerRef.current = null;
        if (!cancelled) setError(`Could not display this PDF: ${getErrorMessage(renderError)}`);
      }
    }).catch((renderError: unknown) => {
      if (!cancelled) setError(`Could not display this PDF: ${getErrorMessage(renderError)}`);
    });
    return () => {
      cancelled = true;
      if (pageWriteTimerRef.current !== null) window.clearTimeout(pageWriteTimerRef.current);
      pageWriteTimerRef.current = null;
      eventBus?.off("pagechanging", onPageChanging);
      viewer?.cleanup();
      pdfViewerRef.current = null;
    };
  }, [busy, kind, pdf]);

  useEffect(() => {
    const viewer = pdfViewerRef.current;
    if (!viewer || kind !== "pdf" || viewer.currentPageNumber === pageNumber) return;
    programmaticPageChangeRef.current = true;
    viewer.currentPageNumber = pageNumber;
    window.setTimeout(() => { programmaticPageChangeRef.current = false; }, 250);
  }, [kind, pageNumber]);

  useEffect(() => {
    if (kind !== "text" || textMode !== "extracted" || session?.can_control) return;
    const stage = stageRef.current;
    const page = stage?.querySelector<HTMLElement>(`[data-reader-page="${pageNumber}"]`);
    if (stage && page) stage.scrollTo({ top: page.offsetTop - 20, behavior: "smooth" });
  }, [kind, pageNumber, session?.can_control, textMode, textPages]);

  useEffect(() => {
    const onFullscreenChange = () => setIsFullscreen(document.fullscreenElement === readerRef.current);
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", onFullscreenChange);
  }, []);

  useEffect(() => {
    if (!session) return;
    let stopped = false;
    const poll = async () => {
      try {
        const latest = await request<ReadingSession>(`/reading-sessions/${session.id}`);
        if (!stopped) {
          setSession(latest);
          if (latest.page_number !== pageNumber) {
            if (pageWriteTimerRef.current !== null) window.clearTimeout(pageWriteTimerRef.current);
            pageWriteTimerRef.current = null;
            setPageNumber(latest.page_number);
            setPageInput(String(latest.page_number));
            setSyncMessage(`The presenter moved everyone to page ${latest.page_number}.`);
          }
        }
      } catch (pollError) {
        if (!stopped) setSyncMessage(getErrorMessage(pollError));
      }
    };
    const timer = window.setInterval(() => { void poll(); }, 900);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [pageNumber, session]);

  useEffect(() => {
    if (!session) return;
    let stopped = false;
    let afterId: string | null = null;
    setSharedAnswers([]);
    const pollSharedAnswers = async () => {
      try {
        const query = afterId ? `?after_id=${encodeURIComponent(afterId)}` : "";
        const latest = await request<SharedReadingAnswer[]>(`/reading-sessions/${session.id}/shared-answers${query}`);
        if (!stopped && latest.length > 0) {
          afterId = latest[latest.length - 1].id;
          setSharedAnswers((previous) => {
            const existing = new Set(previous.map((answer) => answer.id));
            return [...previous, ...latest.filter((answer) => !existing.has(answer.id))].slice(-20);
          });
        }
      } catch (pollError) {
        if (!stopped) setSyncMessage(getErrorMessage(pollError));
      }
    };
    void pollSharedAnswers();
    const timer = window.setInterval(() => { void pollSharedAnswers(); }, 1200);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [session?.id]);

  async function goToPage(value: number) {
    const bounded = Math.max(1, Math.min(pageCount, Math.floor(value || 1)));
    if (session && !session.can_control) return;
    setPageNumber(bounded);
    setPageInput(String(bounded));
    setError("");
    if (pdfViewerRef.current && pdfViewerRef.current.currentPageNumber !== bounded) {
      programmaticPageChangeRef.current = true;
      pdfViewerRef.current.currentPageNumber = bounded;
      window.setTimeout(() => { programmaticPageChangeRef.current = false; }, 250);
    } else if (textMode === "extracted") {
      const page = stageRef.current?.querySelector<HTMLElement>(`[data-reader-page="${bounded}"]`);
      page?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    if (session) {
      try {
        await request(`/reading-sessions/${session.id}`, "", {
          method: "PATCH",
          body: JSON.stringify({ page_number: bounded }),
        });
        setSyncMessage(`Everyone with access is now on page ${bounded}.`);
      } catch (updateError) {
        setError(getErrorMessage(updateError));
      }
    }
  }

  function handleTextScroll(event: UIEvent<HTMLDivElement>) {
    if (textMode !== "extracted" || textPages.length === 0) return;
    const stageTop = event.currentTarget.getBoundingClientRect().top + 24;
    const sections = [...event.currentTarget.querySelectorAll<HTMLElement>("[data-reader-page]")];
    const visiblePage = sections.find((section) => section.getBoundingClientRect().bottom > stageTop);
    const nextPage = Number(visiblePage?.dataset.readerPage);
    if (!nextPage || nextPage === pageNumber) return;
    setPageNumber(nextPage);
    setPageInput(String(nextPage));
    const activeSession = sessionRef.current;
    if (!activeSession?.can_control) return;
    if (pageWriteTimerRef.current !== null) window.clearTimeout(pageWriteTimerRef.current);
    pageWriteTimerRef.current = window.setTimeout(() => {
      pageWriteTimerRef.current = null;
      void request(`/reading-sessions/${activeSession.id}`, "", {
        method: "PATCH",
        body: JSON.stringify({ page_number: nextPage }),
      }).catch((updateError: unknown) => setSyncMessage(getErrorMessage(updateError)));
    }, 350);
  }

  async function submitShare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!shareEmail.trim()) return;
    setShareMessage("");
    try {
      await request(`/documents/${documentId}/shares`, "", {
        method: "POST",
        body: JSON.stringify({ email: shareEmail.trim(), can_control_reading: grantReadingControl }),
      });
      setShareMessage("Share invitation sent. They must accept it before they can open the document.");
      setShareEmail("");
    } catch (shareError) {
      setShareMessage(getErrorMessage(shareError));
    }
  }

  function changeZoom(direction: -1 | 1) {
    const viewer = pdfViewerRef.current;
    if (viewer && kind === "pdf") {
      const next = Math.max(0.5, Math.min(3, viewer.currentScale * (direction > 0 ? 1.15 : 1 / 1.15)));
      viewer.currentScale = next;
      setZoomPercent(Math.round(next * 100));
      return;
    }
    setZoomPercent((current) => Math.max(60, Math.min(200, Math.round(current * (direction > 0 ? 1.15 : 1 / 1.15)))));
  }

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement === readerRef.current) await document.exitFullscreen();
      else await readerRef.current?.requestFullscreen();
    } catch (fullscreenError) {
      setError(getErrorMessage(fullscreenError));
    }
  }

  const canNavigatePages = kind === "pdf" || (kind === "text" && textMode === "extracted");

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || !["+", "=", "-", "_"].includes(event.key)) return;
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
      event.preventDefault();
      changeZoom(event.key === "-" || event.key === "_" ? -1 : 1);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [kind]);

  return <div className="document-reader-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="document-reader" ref={readerRef} role="dialog" aria-modal="true" aria-labelledby="document-reader-title">
      <header className="document-reader-header">
        <div className="document-reader-title"><BookOpen size={20}/><div><h2 id="document-reader-title">{title}</h2><p>{pageCount} page{pageCount === 1 ? "" : "s"} · {textMode === "extracted" ? "extracted text view" : "original document"}</p></div></div>
        <button type="button" className="icon-button" aria-label="Close reader" onClick={onClose}><X size={20}/></button>
      </header>
      <div className="document-reader-toolbar">
        <div className="document-reader-pagination">
          <button type="button" aria-label="Previous page" disabled={pageNumber <= 1 || !canNavigatePages || (session !== null && !session.can_control)} onClick={() => void goToPage(pageNumber - 1)}><ChevronLeft size={18}/></button>
          <form onSubmit={(event) => { event.preventDefault(); void goToPage(Number(pageInput)); }}>
            <label htmlFor="reader-page-number">Page</label>
            <input id="reader-page-number" inputMode="numeric" value={pageInput} onChange={(event) => setPageInput(event.target.value.replace(/\D/g, ""))} onBlur={() => { if (pageInput) void goToPage(Number(pageInput)); }} disabled={!canNavigatePages || (session !== null && !session.can_control)} />
            <span>of {pageCount}</span>
          </form>
          <button type="button" aria-label="Next page" disabled={pageNumber >= pageCount || !canNavigatePages || (session !== null && !session.can_control)} onClick={() => void goToPage(pageNumber + 1)}><ChevronRight size={18}/></button>
        </div>
        <div className="reader-view-controls" aria-label="Document view controls">
          <button type="button" aria-label="Zoom out" disabled={kind === "loading" || kind === "unsupported"} onClick={() => changeZoom(-1)}><ZoomOut size={17}/></button>
          <span>{zoomPercent}%</span>
          <button type="button" aria-label="Zoom in" disabled={kind === "loading" || kind === "unsupported"} onClick={() => changeZoom(1)}><ZoomIn size={17}/></button>
          <button type="button" aria-label={isFullscreen ? "Exit full screen" : "Enter full screen"} onClick={() => void toggleFullscreen()}>{isFullscreen ? <Minimize size={17}/> : <Maximize size={17}/>}</button>
        </div>
        <div className="document-reader-actions">
          {!isLibrary && !shared && <button type="button" onClick={() => { setShareOpen((open) => !open); setShareMessage(""); }}><Share2 size={16}/> Share</button>}
          {onCompareConstitution && <button type="button" onClick={onCompareConstitution}><BookOpen size={16}/> Compare with Constitution</button>}
          <button type="button" className="reader-ai-action" disabled={busy || (!isLibrary && !session)} onClick={() => onAskAI(session?.id)}><Sparkles size={16}/> Use AI to make your work easy</button>
        </div>
      </div>
      {shareOpen && <form className="document-share-form" onSubmit={(event) => void submitShare(event)}>
        <label>Share with a DocuMind account<input type="email" autoComplete="email" value={shareEmail} onChange={(event) => setShareEmail(event.target.value)} placeholder="person@example.com" required /></label>
        <label className="reader-control-grant"><input type="checkbox" checked={grantReadingControl} onChange={(event) => setGrantReadingControl(event.target.checked)} /> Allow this person to control the shared page</label>
        <button type="submit"><Share2 size={15}/> Send invitation</button>
        <p>They must accept before they can read or ask AI about this file. To let someone request access, share this ID: <code>{documentId}</code></p>
        {shareMessage && <small role="status">{shareMessage}</small>}
      </form>}
      {session && <p className="document-reader-sync" role="status"><Check size={14}/>{session.can_control ? "You can control the shared page. Readers follow your scrolling." : "You are following the document owner. The page moves with the presenter."}{syncMessage ? ` ${syncMessage}` : ""}</p>}
      {error && <p className="error document-reader-error" role="alert">{error}</p>}
      {sharedAnswers.length > 0 && <aside className="shared-reading-answers" aria-live="polite">
        <h3>Shared AI answers</h3>
        {sharedAnswers.slice(-3).map((answer) => <article key={answer.id}>
          <small>{answer.shared_by} · {new Date(answer.shared_at).toLocaleTimeString()}</small>
          <p className="shared-reading-question"><strong>Question:</strong> {answer.question}</p>
          <AssistantMessage content={answer.answer}/>
          {answer.sources.length > 0 && <p className="shared-reading-sources">Sources: {answer.sources.map((source) => `${source.filename}${source.page_number ? `, page ${source.page_number}` : ""}`).join("; ")}</p>}
        </article>)}
      </aside>}
      <div className={`document-reader-stage${kind === "pdf" ? " document-reader-stage-pdf" : ""}${session && !session.can_control ? " document-reader-following" : ""}`} ref={stageRef} onScroll={kind === "text" && textMode === "extracted" ? handleTextScroll : undefined}>
        {busy && <p className="document-reader-loading" role="status"><LoaderCircle size={20}/> Loading the original file…</p>}
        {!busy && kind === "pdf" && <div className={`document-reader-pdf-container${session && !session.can_control ? " document-reader-pdf-following" : ""}`} ref={pdfContainerRef}><div className="pdfViewer" ref={viewerElementRef}/></div>}
        {!busy && kind === "image" && <img className="document-reader-image" style={{ width: `${zoomPercent}%` }} src={imageUrl} alt={`${title}, page ${pageNumber}`}/>}
        {!busy && kind === "text" && <div className="document-reader-text-view">
          {textMode === "extracted" && <p className="document-reader-text-note">Readable text from the original {title.toLowerCase().endsWith(".pptx") ? "slides" : "workbook"}; layout and images may differ.</p>}
          {textMode === "extracted" ? textPages.length > 0 ? textPages.map((page) => <section className="document-reader-text-page" data-reader-page={page.page_number} key={page.page_number}>
            <h3>{page.label} {page.page_number}</h3>
            <pre className="document-reader-text" style={{ fontSize: `${16 * zoomPercent / 100}px` }}>{page.content}</pre>
          </section>) : <p className="document-reader-text-empty">No readable text was extracted from this file.</p>
            : <pre className="document-reader-text" style={{ fontSize: `${16 * zoomPercent / 100}px` }}>{textContent}</pre>}
        </div>}
        {!busy && kind === "unsupported" && <div className="document-reader-download"><BookOpen size={36}/><p>This file is available here, but this format cannot be displayed in the built-in reader yet.</p>{downloadUrl && <a href={downloadUrl} download={title}><ArrowRight size={16}/> Download original file</a>}</div>}
      </div>
    </section>
  </div>;
}
