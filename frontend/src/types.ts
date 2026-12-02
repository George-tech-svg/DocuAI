/** A knowledge base is a private collection of the user's documents. */
export interface KnowledgeBase {
  id: string;
  name: string;
  description: string | null;
  is_archived: boolean;
  is_pinned: boolean;
  is_sensitive?: boolean;
  kind?: "standard" | "company_vault" | "matter";
  client_name?: string | null;
  matter_number?: string | null;
  matter_status?: string;
  matter_ai_disabled?: boolean;
  organization_id?: string | null;
  user_id?: string;
  can_upload?: boolean;
}

/** Metadata returned by the document upload and listing endpoints. */
export interface DocumentRecord {
  id: string;
  knowledge_base_id?: string;
  original_filename: string;
  file_size_bytes: number;
  created_at: string;
  page_count: number | null;
  status: string;
  progress_stage: string;
  ocr_used: boolean;
  ocr_confidence: number | null;
  low_ocr_confidence: boolean;
  chunk_count: number;
  processing_error: string | null;
  is_archived: boolean;
  is_pinned: boolean;
  shared?: boolean;
  uploaded_by_user_id?: string | null;
  uploaded_by_name?: string | null;
  uploaded_by_email?: string | null;
}

export interface SharedDocument extends Omit<DocumentRecord, "id" | "original_filename"> {
  id: string;
  document_id: string;
  filename: string;
  content_type: string;
  owner_name: string | null;
  owner_email: string | null;
  recipient_name: string | null;
  recipient_email: string | null;
  share_status: "pending" | "requested" | "accepted" | "declined" | "revoked";
  can_control_reading: boolean;
  recipient_knowledge_base_id: string | null;
}

export interface SharedReadingAnswer {
  id: string;
  question: string;
  answer: string;
  sources: {
    document_id?: string;
    filename: string;
    page_number?: number;
    excerpt?: string;
    source_type?: "document" | "library";
    section_title?: string;
  }[];
  shared_by: string;
  shared_at: string;
}

export interface ReadingSession {
  id: string;
  document_id: string;
  page_number: number;
  updated_at: string;
  expires_at: string;
  can_control: boolean;
}

/** One source passage supporting an AI answer. */
export interface AnswerSource {
  document_id: string | null;
  filename: string;
  page_number: number | null;
  excerpt: string;
  source_type?: "document" | "library";
  version_label?: string | null;
  section_title?: string | null;
  source_url?: string | null;
}

/** One message displayed in the chat panel. */
export interface ChatRequestPayload {
  scope_type: "document" | "folder" | "library" | "folder_library" | "document_library";
  scope_id: string | null;
  library_collection_id: string | null;
  library_document_id: string | null;
  question: string;
  conversation_id: string | null;
  visibility: "private" | "shared";
}

export interface ChatMessage {
  message_id?: string;
  client_id?: string;
  role: "user" | "assistant";
  content: string;
  question?: string;
  is_error?: boolean;
  is_streaming?: boolean;
  retry_payload?: ChatRequestPayload;
  shared_question?: string;
  shared_broadcast_id?: string;
  shared_with_readers?: boolean;
  sources?: AnswerSource[];
  actor_name?: string | null;
  confidence_label?: "Strong match" | "Partial match" | "Weak match" | "Document overview";
  confidence_score?: number | null;
  answer_language?: "en" | "sw" | "mixed";
  feedback_status?: "up" | "down" | "report";
}

export interface ConversationRecord {
  id: string;
  user_id?: string;
  title: string;
  knowledge_base_id: string | null;
  document_id: string | null;
  scope_type: "document" | "folder" | "library" | "folder_library" | "document_library";
  library_collection_id?: string | null;
  library_document_id?: string | null;
  visibility?: "private" | "shared";
  created_at: string;
  is_archived: boolean;
  is_pinned: boolean;
}

export interface SavedChatMessage extends ChatMessage {
  id: string;
  created_at: string;
  metadata?: { search_query?: string; answer_language?: "en" | "sw" | "mixed"; confidence_score?: number | null; confidence_label?: "Strong match" | "Partial match" | "Weak match" | "Document overview" };
  actor_user_id?: string | null;
  actor_email?: string | null;
  feedback_status?: "up" | "down" | "report";
}

export interface AuthenticationResponse {
  access_token?: string;
  user: UserProfile;
}

export interface UserProfile {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  answer_language?: "auto" | "en" | "sw";
  help_language?: "en" | "sw";
}

export interface KnowledgeBaseListResponse {
  items: KnowledgeBase[];
  total: number;
}

export interface DocumentListResponse {
  items: DocumentRecord[];
  total: number;
}

export interface DocumentUploadResponse {
  document: DocumentRecord;
  message: string;
}

export interface ChatResponse {
  answer: string;
  conversation_id: string;
  assistant_message_id: string;
  sources: AnswerSource[];
  answer_language: "en" | "sw" | "mixed";
  confidence_score: number | null;
  confidence_label: "Strong match" | "Partial match" | "Weak match" | "Document overview";
  search_query: string;
}
