import { useEffect, useRef, useState } from "react";
import { BookOpen } from "lucide-react";
import { API_BASE_URL } from "./api";
import { getDocument } from "./pdfRuntime";

export default function DocumentCover({ filePath, title, className = "" }: { filePath: string; title: string; className?: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [visible, setVisible] = useState(false);
  const [imageUrl, setImageUrl] = useState("");
  const [coverReady, setCoverReady] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "200px" });
    observer.observe(host);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible) return;
    let cancelled = false;
    let objectUrl = "";
    let loadingTask: ReturnType<typeof getDocument> | undefined;
    void (async () => {
      try {
        const response = await fetch(`${API_BASE_URL}${filePath}`, { credentials: "include" });
        if (!response.ok) return;
        const blob = await response.blob();
        if (blob.type.startsWith("image/")) {
          objectUrl = URL.createObjectURL(blob);
          if (!cancelled) {
            setImageUrl(objectUrl);
            setCoverReady(true);
          }
          return;
        }
        if (blob.type !== "application/pdf") return;
        loadingTask = getDocument({ data: new Uint8Array(await blob.arrayBuffer()) });
        const pdf = await loadingTask.promise;
        const page = await pdf.getPage(1);
        const canvas = canvasRef.current;
        const context = canvas?.getContext("2d");
        if (!canvas || !context || cancelled) return;
        const baseViewport = page.getViewport({ scale: 1 });
        const scale = Math.min(1.2, 220 / baseViewport.width);
        const viewport = page.getViewport({ scale });
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await page.render({ canvasContext: context, viewport }).promise;
        if (!cancelled) setCoverReady(true);
      } catch {
        // A missing thumbnail should not prevent opening the document.
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      void loadingTask?.destroy();
    };
  }, [filePath, visible]);

  return <div ref={hostRef} className={`document-cover ${className}`.trim()} aria-label={`${title} cover`}>
    {imageUrl ? <img src={imageUrl} alt={`Cover of ${title}`} /> : <canvas ref={canvasRef} aria-hidden="true" />}
    {!coverReady && <div className="document-cover-placeholder"><BookOpen size={28}/><span>Document</span></div>}
  </div>;
}
