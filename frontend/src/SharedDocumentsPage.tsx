import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ArrowLeft, BookOpen, Check, Share2, X } from "lucide-react";
import { getErrorMessage, request } from "./api";
import DocumentCover from "./DocumentCover";
import DocumentReader from "./DocumentReader";
import type { KnowledgeBaseListResponse, ReadingSession, SharedDocument } from "./types";

export default function SharedDocumentsPage({
  token,
  onBack,
  onAskAI,
  onCompareConstitution,
}: {
  token: string;
  onBack: () => void;
  onAskAI: (document: SharedDocument, readingSessionId?: string) => void;
  onCompareConstitution: (document: SharedDocument) => void;
}) {
  const [incoming, setIncoming] = useState<SharedDocument[]>([]);
  const [requests, setRequests] = useState<SharedDocument[]>([]);
  const [shared, setShared] = useState<SharedDocument[]>([]);
  const [outgoing, setOutgoing] = useState<SharedDocument[]>([]);
  const [folders, setFolders] = useState<KnowledgeBaseListResponse["items"]>([]);
  const [destinationByShare, setDestinationByShare] = useState<Record<string, string>>({});
  const [readerDocument, setReaderDocument] = useState<SharedDocument | null>(null);
  const [requestDocumentId, setRequestDocumentId] = useState("");
  const [requestMessage, setRequestMessage] = useState("");
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const [offers, accessRequests, accepted, sent, folderList] = await Promise.all([
        request<SharedDocument[]>("/document-shares/incoming", token),
        request<SharedDocument[]>("/document-shares/requests", token),
        request<SharedDocument[]>("/documents/shared", token),
        request<SharedDocument[]>("/document-shares/outgoing", token),
        request<KnowledgeBaseListResponse>("/knowledge-bases", token),
      ]);
      setIncoming(offers);
      setRequests(accessRequests);
      setShared(accepted);
      setOutgoing(sent);
      setFolders(folderList.items.filter((folder) => !folder.organization_id));
      setDestinationByShare((previous) => {
        const next = { ...previous };
        for (const offer of offers) {
          if (!next[offer.id]) next[offer.id] = folderList.items.find((folder) => !folder.organization_id)?.id ?? "";
        }
        return next;
      });
    } catch (loadError) {
      setError(getErrorMessage(loadError));
    }
  }

  useEffect(() => { void refresh(); }, [token]);

  async function respond(shareId: string, accept: boolean) {
    setError("");
    try {
      await request(`/document-shares/${shareId}/respond`, token, {
        method: "POST",
        body: JSON.stringify({
          accept,
          knowledge_base_id: accept ? destinationByShare[shareId] || null : null,
        }),
      });
      await refresh();
    } catch (actionError) { setError(getErrorMessage(actionError)); }
  }

  async function decideRequest(shareId: string, accept: boolean) {
    setError("");
    try {
      await request(`/document-shares/${shareId}/decide-request`, token, {
        method: "POST",
        body: JSON.stringify({ accept }),
      });
      await refresh();
    } catch (actionError) { setError(getErrorMessage(actionError)); }
  }

  async function revoke(shareId: string) {
    setError("");
    try {
      await request(`/document-shares/${shareId}/revoke`, token, { method: "POST" });
      await refresh();
    } catch (actionError) { setError(getErrorMessage(actionError)); }
  }

  async function setReadingControl(shareId: string, canControl: boolean) {
    setError("");
    try {
      await request(`/document-shares/${shareId}/control`, token, {
        method: "PATCH",
        body: JSON.stringify({ can_control_reading: canControl }),
      });
      await refresh();
    } catch (actionError) { setError(getErrorMessage(actionError)); }
  }

  async function requestAccess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const documentId = requestDocumentId.trim();
    if (!documentId) return;
    setError("");
    setRequestMessage("");
    try {
      const response = await request<{ message: string }>(`/documents/${encodeURIComponent(documentId)}/share-requests`, token, { method: "POST" });
      setRequestMessage(response.message);
      setRequestDocumentId("");
    } catch (requestError) { setError(getErrorMessage(requestError)); }
  }

  async function askWithAI(document: SharedDocument) {
    setError("");
    try {
      const session = await request<ReadingSession>(`/documents/${document.document_id}/reading-session`, token, { method: "POST" });
      onAskAI(document, session.id);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  return <main className="shared-documents-page">
    <header>
      <button type="button" className="legal-back" onClick={onBack}><ArrowLeft size={17}/> Back to workspace</button>
      <h1><Share2/> Shared documents</h1>
      <p>Accept a document into one of your personal folders. The original stays with its owner; everyone reads the same version and shared page.</p>
    </header>
    {error && <p className="error" role="alert">{error}</p>}
    <form className="shared-access-request-form" onSubmit={(event) => void requestAccess(event)}>
      <label>Request access using the document ID supplied by its owner
        <input value={requestDocumentId} onChange={(event) => setRequestDocumentId(event.target.value)} placeholder="Document ID" required />
      </label>
      <button type="submit">Request access</button>
      {requestMessage && <p role="status">{requestMessage}</p>}
    </form>

    {incoming.length > 0 && <section className="shared-documents-section">
      <h2>Invitations to read</h2>
      {incoming.map((item) => <article className="shared-document-card" key={item.id}>
        <DocumentCover filePath={`/documents/${item.document_id}/file`} title={item.filename}/>
        <div className="shared-document-details"><h3>{item.filename}</h3><p>Shared by {item.owner_name ?? item.owner_email ?? "another account"}</p>
          <label>Save in a personal folder
            <select value={destinationByShare[item.id] ?? ""} onChange={(event) => setDestinationByShare((previous) => ({ ...previous, [item.id]: event.target.value }))}>
              <option value="">Do not add to a folder</option>{folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}
            </select>
          </label>
          <div className="shared-document-actions">
            <button type="button" onClick={() => void respond(item.id, true)}><Check size={15}/> Accept access</button>
            <button type="button" className="secondary" onClick={() => void respond(item.id, false)}><X size={15}/> Decline</button>
          </div>
        </div>
      </article>)}
    </section>}

    {requests.length > 0 && <section className="shared-documents-section">
      <h2>Access requests for your documents</h2>
      {requests.map((item) => <article className="shared-request-row" key={item.id}>
        <div><strong>{item.filename}</strong><p>{item.recipient_name ?? item.recipient_email} requested access.</p></div>
        <div className="shared-document-actions"><button type="button" onClick={() => void decideRequest(item.id, true)}><Check size={15}/> Allow</button><button type="button" className="secondary" onClick={() => void decideRequest(item.id, false)}><X size={15}/> Decline</button></div>
      </article>)}
    </section>}

    <section className="shared-documents-section">
      <h2>Available to you</h2>
      {shared.length ? shared.map((item) => <article className="shared-document-card" key={item.id}>
        <button type="button" className="shared-document-cover-button" onClick={() => setReaderDocument(item)} aria-label={`Read ${item.filename}`}>
          <DocumentCover filePath={`/documents/${item.document_id}/file`} title={item.filename}/>
        </button>
        <div className="shared-document-details"><h3>{item.filename}</h3><p>Shared by {item.owner_name ?? item.owner_email ?? "another account"}{item.page_count ? ` · ${item.page_count} pages` : ""}</p>
          <div className="shared-document-actions"><button type="button" onClick={() => setReaderDocument(item)}><BookOpen size={15}/> Read original</button>
            <button type="button" className="reader-ai-action" disabled={item.status !== "ready"} onClick={() => void askWithAI(item)}>Use AI to make your work easy</button>
          </div>
        </div>
      </article>) : <p className="muted">No accepted shares yet. Accept an invitation above to read a document.</p>}
    </section>

    {outgoing.some((item) => ["pending", "accepted"].includes(item.share_status)) && <section className="shared-documents-section">
      <h2>Shares you sent</h2>
      {outgoing.filter((item) => ["pending", "accepted"].includes(item.share_status)).map((item) => <article className="shared-request-row" key={item.id}>
        <div><strong>{item.filename}</strong><p>{item.share_status === "accepted" ? "Accepted" : "Waiting for recipient"} · {item.recipient_name ?? item.recipient_email}</p>
          <label className="shared-reading-control"><input type="checkbox" checked={item.can_control_reading} onChange={(event) => void setReadingControl(item.id, event.target.checked)} /> Allow this person to control the shared page</label>
        </div>
        <button type="button" className="secondary" onClick={() => void revoke(item.id)}>Revoke access</button>
      </article>)}
    </section>}
    {incoming.length === 0 && requests.length === 0 && shared.length === 0 && outgoing.length === 0 && <p className="muted">No shared documents or pending requests.</p>}
    {readerDocument && <DocumentReader
      documentId={readerDocument.document_id}
      title={readerDocument.filename}
      pageCount={readerDocument.page_count}
      shared
      onClose={() => setReaderDocument(null)}
      onAskAI={(readingSessionId) => { onAskAI(readerDocument, readingSessionId); setReaderDocument(null); }}
      onCompareConstitution={() => { onCompareConstitution(readerDocument); setReaderDocument(null); }}
    />}
  </main>;
}
