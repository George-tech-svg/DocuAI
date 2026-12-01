import { useEffect, useState } from "react";
import { ArrowLeft, BookOpen, Search } from "lucide-react";
import { getErrorMessage, request } from "./api";
import { HelpLink } from "./HelpSystem";
import DocumentCover from "./DocumentCover";
import DocumentReader from "./DocumentReader";

type Collection = { id: string; slug: string; name: string; description: string; category: string; ready_document_count: number };
type LibraryDocument = { id: string; collection_id: string; collection_name: string; title: string; short_name: string; publisher: string; source_url: string | null; version_label: string; document_date: string | null; effective_from: string | null; page_count: number | null };
type SearchResult = { document_id: string; collection_id: string; title: string; version_label: string; publisher: string; collection_name: string; page_number: number | null; section_title: string | null; excerpt: string; source_url: string | null; page_count?: number | null };
type SelectedLibraryDocument = { id: string; collection_id: string; title: string; page_count: number | null };

export default function LibraryPage({ token, onBack, onAsk, onAskDocument }: {
  token: string;
  onBack: () => void;
  onAsk: (collectionId: string | null) => void;
  onAskDocument: (document: SelectedLibraryDocument) => void;
}) {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [documents, setDocuments] = useState<LibraryDocument[]>([]);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [collectionId, setCollectionId] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [readerDocument, setReaderDocument] = useState<SelectedLibraryDocument | null>(null);

  useEffect(() => {
    void request<Collection[]>("/library/collections", token).then(setCollections).catch((loadError) => setError(getErrorMessage(loadError)));
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    const trimmedQuery = query.trim();
    setLoadingDocuments(true);
    if (trimmedQuery.length >= 2) setResults([]);
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams();
      if (collectionId) params.set("collection_id", collectionId);
      if (trimmedQuery.length >= 2) params.set("q", trimmedQuery);
      const requestPath = trimmedQuery.length >= 2
        ? `/library/search?${params}`
        : `/library/documents?${params}`;
      void (async () => {
        try {
          if (trimmedQuery.length >= 2) setResults(await request<SearchResult[]>(requestPath, token, { signal: controller.signal }));
          else {
            setDocuments(await request<LibraryDocument[]>(requestPath, token, { signal: controller.signal }));
            setResults([]);
          }
        } catch (loadError) {
          if (!controller.signal.aborted) setError(getErrorMessage(loadError));
        } finally {
          if (!controller.signal.aborted) setLoadingDocuments(false);
        }
      })();
    }, trimmedQuery.length >= 2 ? 250 : 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [token, collectionId, query]);

  function openReader(document: SelectedLibraryDocument) {
    setReaderDocument(document);
  }

  function renderDocument(document: LibraryDocument | SearchResult) {
    const id = "document_id" in document ? document.document_id : document.id;
    const item: SelectedLibraryDocument = {
      id,
      collection_id: document.collection_id,
      title: document.title,
      page_count: "page_count" in document ? document.page_count ?? null : null,
    };
    return <article className="library-document-card" key={`${id}-${"page_number" in document ? document.page_number ?? "" : "listed"}`}>
      <button type="button" className="library-cover-button" onClick={() => openReader(item)} aria-label={`Read ${document.title}`}>
        <DocumentCover filePath={`/library/documents/${id}/file`} title={document.title}/>
      </button>
      <div className="library-document-details">
        <h3>{document.title}{"version_label" in document ? ` · ${document.version_label}` : ""}</h3>
        <p>{document.publisher} · {document.collection_name}{"section_title" in document && document.section_title ? ` · ${document.section_title}` : ""}{"page_number" in document && document.page_number ? ` · page ${document.page_number}` : ""}</p>
        {"excerpt" in document && <p>{document.excerpt}</p>}
        {document.source_url && <a href={document.source_url} target="_blank" rel="noreferrer">Official source</a>}
        <div className="library-document-actions">
          <button type="button" onClick={() => openReader(item)}><BookOpen size={15}/> Read original</button>
          <button type="button" className="reader-ai-action" onClick={() => onAskDocument(item)}>Use AI to make your work easy</button>
          {"page_number" in document && <button type="button" className="secondary" onClick={() => onAsk(document.collection_id)}>Ask about this group</button>}
        </div>
      </div>
    </article>;
  }

  return <main className="library-page">
    <header>
      <button type="button" className="legal-back" onClick={onBack}><ArrowLeft size={17}/> Back to folders</button>
      <div className="help-section-heading"><h1><BookOpen/> Kenyan public documents</h1><HelpLink helpId="library.browse"/></div>
      <p>Read official documents in the library, or ask questions grounded in a selected document.</p>
    </header>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="library-actions">
      <label>Document group<select value={collectionId} onChange={(event) => setCollectionId(event.target.value)}><option value="">All documents</option>{collections.map((collection) => <option key={collection.id} value={collection.id}>{collection.name} ({collection.ready_document_count})</option>)}</select></label>
      <label className="library-search"><Search size={18}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by title, publisher, or topic"/></label>
      <button type="button" className="primary" onClick={() => onAsk(collectionId || null)}>Ask {collectionId ? "about this group" : "about these documents"}</button>
    </div>
    <section className="library-collections">
      <div className="help-section-heading"><h2>Document groups</h2><HelpLink helpId="library.search"/></div>
      <div>{collections.map((collection) => <button key={collection.id} className={collectionId === collection.id ? "selected" : ""} type="button" onClick={() => setCollectionId(collectionId === collection.id ? "" : collection.id)}><strong>{collection.name}</strong><span>{collection.ready_document_count} documents</span></button>)}</div>
    </section>
    <section className="library-documents">
      <div className="help-section-heading"><h2>{query.trim().length >= 2 ? "Matching text" : "Official documents"}</h2><HelpLink helpId="library.ask"/></div>
      {loadingDocuments ? <p role="status">Loading documents…</p>
        : query.trim().length >= 2 ? results.length ? results.map(renderDocument) : <p>No matching text found.</p> : documents.length ? documents.map(renderDocument) : <p>No official documents are available yet.</p>}
    </section>
    {readerDocument && <DocumentReader
      documentId={readerDocument.id}
      title={readerDocument.title}
      pageCount={readerDocument.page_count}
      isLibrary
      onClose={() => setReaderDocument(null)}
      onAskAI={() => { onAskDocument(readerDocument); setReaderDocument(null); }}
    />}
  </main>;
}
