import { FormEvent, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpen, Check, ChevronLeft, ChevronRight, LoaderCircle, Share2, Sparkles, X } from "lucide-react";
import type { PDFDocumentProxy, PDFPageProxy, RenderTask } from "pdfjs-dist";
import { API_BASE_URL, getErrorMessage, request } from "./api";
import { getDocument, TextLayer } from "./pdfRuntime";
import "pdfjs-dist/web/pdf_viewer.css";

type ReadingSession = { id: string; document_id: string; page_number: number; updated_at: string };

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
  onAskAI: () => void;
  onCompareConstitution?: () => void;
}) {
  const [kind, setKind] = useState<"loading" | "pdf" | "image" | "text" | "unsupported">("loading");
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [textContent, setTextContent] = useState("");
  const [downloadUrl, setDownloadUrl] = useState("");
  const [pageCount, setPageCount] = useState(initialPageCount ?? 1);
  const [pageNumber, setPageNumber] = useState(1);
  const [pageInput, setPageInput] = useState("1");
  const [session, setSession] = useState<ReadingSession | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shareEmail, setShareEmail] = useState("");
  const [shareOpen, setShareOpen] = useState(false);
  const [shareMessage, setShareMessage] = useState("");
  const [syncMessage, setSyncMessage] = useState("");
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textLayerRef = useRef<HTMLDivElement>(null);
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
        const blob = await fetchFile(filePath);
        objectUrl = URL.createObjectURL(blob);
        if (cancelled) return;
        setDownloadUrl(objectUrl);
        const suffix = title.toLowerCase().split(".").pop() ?? "";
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
          setPageCount(initialPageCount ?? 1);
          setKind("text");
        } else if (blob.type.startsWith("text/") || ["txt", "md", "csv", "json", "html"].includes(suffix)) {
          setTextContent(await blob.text());
          setPageCount(initialPageCount ?? 1);
          setKind("text");
        } else {
          setKind("unsupported");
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
    if (!pdf || kind !== "pdf" || !canvasRef.current || !textLayerRef.current) return;
    let cancelled = false;
    let renderTask: RenderTask | undefined;
    let textLayer: InstanceType<typeof TextLayer> | undefined;
    void (async () => {
      try {
        const page: PDFPageProxy = await pdf.getPage(pageNumber);
        const canvas = canvasRef.current;
        const context = canvas?.getContext("2d");
        const textContainer = textLayerRef.current;
        if (!canvas || !context || !textContainer || cancelled) return;
        const baseViewport = page.getViewport({ scale: 1 });
        const availableWidth = Math.max(280, (stageRef.current?.clientWidth ?? 760) - 48);
        const scale = Math.min(1.65, availableWidth / baseViewport.width);
        const viewport = page.getViewport({ scale });
        const outputScale = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.ceil(viewport.width * outputScale);
        canvas.height = Math.ceil(viewport.height * outputScale);
        canvas.style.width = `${Math.ceil(viewport.width)}px`;
        canvas.style.height = `${Math.ceil(viewport.height)}px`;
        textContainer.replaceChildren();
        textContainer.style.width = `${Math.ceil(viewport.width)}px`;
        textContainer.style.height = `${Math.ceil(viewport.height)}px`;
        renderTask = page.render({
          canvasContext: context,
          viewport,
          transform: outputScale === 1 ? undefined : [outputScale, 0, 0, outputScale, 0, 0],
        });
        textLayer = new TextLayer({
          textContentSource: await page.getTextContent(),
          container: textContainer,
          viewport,
        });
        await Promise.all([renderTask.promise, textLayer.render()]);
      } catch (renderError) {
        if (!cancelled) setError(getErrorMessage(renderError));
      }
    })();
    return () => {
      cancelled = true;
      renderTask?.cancel();
      textLayer?.cancel();
    };
  }, [kind, pageNumber, pdf]);

  useEffect(() => {
    if (!session) return;
    let stopped = false;
    const poll = async () => {
      try {
        const latest = await request<ReadingSession>(`/reading-sessions/${session.id}`);
        if (!stopped && latest.page_number !== pageNumber) {
          setPageNumber(latest.page_number);
          setPageInput(String(latest.page_number));
          setSyncMessage(`A reader moved everyone to page ${latest.page_number}.`);
        }
      } catch (pollError) {
        if (!stopped) setSyncMessage(getErrorMessage(pollError));
      }
    };
    const timer = window.setInterval(() => { void poll(); }, 1800);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [pageNumber, session]);

  async function goToPage(value: number) {
    const bounded = Math.max(1, Math.min(pageCount, Math.floor(value || 1)));
    setPageNumber(bounded);
    setPageInput(String(bounded));
    setError("");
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

  async function submitShare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!shareEmail.trim()) return;
    setShareMessage("");
    try {
      await request(`/documents/${documentId}/shares`, "", {
        method: "POST",
        body: JSON.stringify({ email: shareEmail.trim() }),
      });
      setShareMessage("Share invitation sent. They must accept it before they can open the document.");
      setShareEmail("");
    } catch (shareError) {
      setShareMessage(getErrorMessage(shareError));
    }
  }

  return <div className="document-reader-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="document-reader" role="dialog" aria-modal="true" aria-labelledby="document-reader-title">
      <header className="document-reader-header">
        <div className="document-reader-title"><BookOpen size={20}/><div><h2 id="document-reader-title">{title}</h2><p>{pageCount} page{pageCount === 1 ? "" : "s"} · original document</p></div></div>
        <button type="button" className="icon-button" aria-label="Close reader" onClick={onClose}><X size={20}/></button>
      </header>
      <div className="document-reader-toolbar">
        <div className="document-reader-pagination">
          <button type="button" aria-label="Previous page" disabled={pageNumber <= 1 || kind !== "pdf"} onClick={() => void goToPage(pageNumber - 1)}><ChevronLeft size={18}/></button>
          <form onSubmit={(event) => { event.preventDefault(); void goToPage(Number(pageInput)); }}>
            <label htmlFor="reader-page-number">Page</label>
            <input id="reader-page-number" inputMode="numeric" value={pageInput} onChange={(event) => setPageInput(event.target.value.replace(/\D/g, ""))} onBlur={() => { if (pageInput) void goToPage(Number(pageInput)); }} disabled={kind !== "pdf"} />
            <span>of {pageCount}</span>
          </form>
          <button type="button" aria-label="Next page" disabled={pageNumber >= pageCount || kind !== "pdf"} onClick={() => void goToPage(pageNumber + 1)}><ChevronRight size={18}/></button>
        </div>
        <div className="document-reader-actions">
          {!isLibrary && !shared && <button type="button" onClick={() => { setShareOpen((open) => !open); setShareMessage(""); }}><Share2 size={16}/> Share</button>}
          {onCompareConstitution && <button type="button" onClick={onCompareConstitution}><BookOpen size={16}/> Compare with Constitution</button>}
          <button type="button" className="reader-ai-action" onClick={onAskAI}><Sparkles size={16}/> Use AI to make your work easy</button>
        </div>
      </div>
      {shareOpen && <form className="document-share-form" onSubmit={(event) => void submitShare(event)}>
        <label>Share with a DocuMind account<input type="email" autoComplete="email" value={shareEmail} onChange={(event) => setShareEmail(event.target.value)} placeholder="person@example.com" required /></label>
        <button type="submit"><Share2 size={15}/> Send invitation</button>
        <p>They must accept before they can read or ask AI about this file. To let someone request access, share this ID: <code>{documentId}</code></p>
        {shareMessage && <small role="status">{shareMessage}</small>}
      </form>}
      {session && <p className="document-reader-sync" role="status"><Check size={14}/> Synchronized reading is on. Page changes are shared with people who have access.{syncMessage ? ` ${syncMessage}` : ""}</p>}
      {error && <p className="error document-reader-error" role="alert">{error}</p>}
      <div className="document-reader-stage" ref={stageRef}>
        {busy && <p className="document-reader-loading" role="status"><LoaderCircle size={20}/> Loading the original file…</p>}
        {!busy && kind === "pdf" && <div className="pdf-reader-page"><canvas ref={canvasRef}/><div className="textLayer" ref={textLayerRef}/></div>}
        {!busy && kind === "image" && <img className="document-reader-image" src={imageUrl} alt={`${title}, page ${pageNumber}`}/>}
        {!busy && kind === "text" && <pre className="document-reader-text">{textContent}</pre>}
        {!busy && kind === "unsupported" && <div className="document-reader-download"><BookOpen size={36}/><p>This file is available here, but this format cannot be displayed in the built-in reader yet.</p>{downloadUrl && <a href={downloadUrl} download={title}><ArrowRight size={16}/> Download original file</a>}</div>}
      </div>
    </section>
  </div>;
}
