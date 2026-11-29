"""Validated inputs and structured evidence for legal research workflows."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator

LEGAL_WARNING = 'Research aid only. A qualified advocate must verify.'


class JudgmentSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    court: str | None = Field(default=None, max_length=200)
    year: int | None = Field(default=None, ge=1900, le=2200)
    answer: bool = True
    matter_knowledge_base_id: UUID | None = None


class LegalEvidence(BaseModel):
    value: str = Field(min_length=1, max_length=3000)
    source_id: str = Field(pattern=r'^J\d+$|^D\d+$')
    quote: str = Field(min_length=3, max_length=1800)


class LegalResearchOutput(BaseModel):
    answer: str = Field(min_length=1, max_length=5000)
    cited_quotes: list[LegalEvidence] = Field(min_length=1, max_length=12)
    warning: str = LEGAL_WARNING


class ContractReviewRequest(BaseModel):
    document_id: UUID
    matter_knowledge_base_id: UUID | None = None
    playbook_id: UUID | None = None


class ContractClause(BaseModel):
    value: str = Field(min_length=1, max_length=2000)
    source_id: str = Field(pattern=r'^D\d+$')
    quote: str = Field(min_length=3, max_length=1500)


class ContractIssue(BaseModel):
    clause: str = Field(min_length=2, max_length=160)
    finding: Literal['missing', 'unusual', 'one_sided', 'playbook_gap', 'review']
    severity: Literal['low', 'medium', 'high'] = 'medium'
    explanation: str = Field(min_length=2, max_length=1000)
    source_id: str = Field(pattern=r'^D\d+$')
    quote: str = Field(min_length=3, max_length=1500)


class ContractReviewOutput(BaseModel):
    parties: list[ContractClause] = Field(default_factory=list, max_length=12)
    term: list[ContractClause] = Field(default_factory=list, max_length=12)
    payment_terms: list[ContractClause] = Field(default_factory=list, max_length=16)
    termination: list[ContractClause] = Field(default_factory=list, max_length=16)
    renewal: list[ContractClause] = Field(default_factory=list, max_length=16)
    liability: list[ContractClause] = Field(default_factory=list, max_length=16)
    indemnity: list[ContractClause] = Field(default_factory=list, max_length=16)
    confidentiality: list[ContractClause] = Field(default_factory=list, max_length=16)
    governing_law: list[ContractClause] = Field(default_factory=list, max_length=12)
    dispute_resolution: list[ContractClause] = Field(default_factory=list, max_length=16)
    issues: list[ContractIssue] = Field(default_factory=list, max_length=100)
    warning: str = LEGAL_WARNING


class MatterCreateRequest(BaseModel):
    organization_id: UUID
    name: str = Field(min_length=2, max_length=150)
    client_name: str = Field(min_length=1, max_length=200)
    matter_number: str = Field(min_length=1, max_length=120)
    matter_status: Literal['open', 'pending', 'closed', 'archived'] = 'open'


class MatterUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    client_name: str | None = Field(default=None, min_length=1, max_length=200)
    matter_number: str | None = Field(default=None, min_length=1, max_length=120)
    matter_status: Literal['open', 'pending', 'closed', 'archived'] | None = None
    matter_ai_disabled: bool | None = None


class MatterMemberUpdate(BaseModel):
    user_id: UUID
    role: Literal['owner', 'admin', 'member', 'viewer'] = 'member'


class MatterPlaybookInput(BaseModel):
    organization_id: UUID
    name: str = Field(min_length=2, max_length=160)
    clauses: list[str] = Field(min_length=1, max_length=50)


class MatterDeadlineInput(BaseModel):
    document_id: UUID
    title: str = Field(min_length=2, max_length=300)
    kind: Literal['hearing', 'filing_deadline', 'limitation', 'mention']
    due_at: datetime
    source_page: int | None = Field(default=None, ge=1)
    source_excerpt: str = Field(min_length=10, max_length=4000)


class CitationCheckRequest(BaseModel):
    draft: str = Field(min_length=5, max_length=20000)


class CitationMemoRequest(BaseModel):
    title: str = Field(default='Legal research memo', min_length=2, max_length=200)
    research_run_ids: list[UUID] = Field(default_factory=list, max_length=50)

