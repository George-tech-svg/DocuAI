from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import collaboration


class ReaderDb:
    def __init__(self, rows=()):
        self.rows = rows

    def execute(self, _statement):
        return SimpleNamespace(all=lambda: self.rows)


def test_reader_text_groups_ordered_chunks_into_pages(monkeypatch):
    document = SimpleNamespace(id=uuid4(), status="ready")
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: document)
    db = ReaderDb([
        (1, "Slide one"),
        (1, "continued"),
        (2, "Slide two"),
    ])

    result = collaboration.read_document_text(document.id, SimpleNamespace(), db)

    assert result == {
        "pages": [
            {"page_number": 1, "content": "Slide one\ncontinued"},
            {"page_number": 2, "content": "Slide two"},
        ],
    }


def test_reader_text_rejects_documents_still_processing(monkeypatch):
    document = SimpleNamespace(id=uuid4(), status="processing")
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: document)

    with pytest.raises(HTTPException) as error:
        collaboration.read_document_text(document.id, SimpleNamespace(), ReaderDb())

    assert error.value.status_code == 409


@pytest.mark.parametrize(
    ("manage_access", "granted", "expected"),
    [(True, False, True), (False, False, False), (False, True, True)],
)
def test_reading_control_requires_manage_access_or_an_explicit_grant(
    monkeypatch, manage_access, granted, expected,
):
    monkeypatch.setattr(collaboration, "can", lambda *_args: manage_access)
    db = SimpleNamespace(scalar=lambda _statement: "share-id" if granted else None)
    document = SimpleNamespace(id=uuid4())

    assert collaboration._can_control_reading(db, SimpleNamespace(id=uuid4()), document) is expected


def test_document_owner_can_change_an_active_share_control_grant(monkeypatch):
    owner = SimpleNamespace(id=uuid4())
    share = SimpleNamespace(
        owner_user_id=owner.id,
        status="accepted",
        can_control_reading=False,
        updated_at=None,
    )
    db = SimpleNamespace(
        get=lambda *_args: share,
        commit=lambda: None,
        refresh=lambda _share: None,
    )
    monkeypatch.setattr(
        collaboration,
        "_share_view",
        lambda value: {"can_control_reading": value.can_control_reading},
    )

    result = collaboration.update_share_reading_control(
        uuid4(),
        collaboration.ShareControl(can_control_reading=True),
        owner,
        db,
    )

    assert share.can_control_reading is True
    assert result["can_control_reading"] is True


def test_non_controller_cannot_move_a_shared_reading_session(monkeypatch):
    reader = SimpleNamespace(id=uuid4())
    document = SimpleNamespace(id=uuid4())
    session = SimpleNamespace(
        document_id=document.id,
        expires_at=collaboration.datetime.now(collaboration.timezone.utc)
        + collaboration.timedelta(minutes=5),
    )
    db = SimpleNamespace(get=lambda *_args: session)
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: document)
    monkeypatch.setattr(collaboration, "_can_control_reading", lambda *_args: False)

    with pytest.raises(HTTPException) as error:
        collaboration.update_reading_session(
            uuid4(),
            collaboration.PageUpdate(page_number=2),
            reader,
            db,
        )

    assert error.value.status_code == 403


def test_shared_answer_is_saved_only_for_the_active_document_session(monkeypatch):
    document = SimpleNamespace(id=uuid4())
    now = collaboration.datetime.now(collaboration.timezone.utc)
    session = SimpleNamespace(
        id=uuid4(),
        document_id=document.id,
        page_number=1,
        updated_at=now,
        expires_at=now + collaboration.timedelta(hours=1),
    )
    saved_messages = []
    db = SimpleNamespace(
        get=lambda *_args: session,
        add=saved_messages.append,
        commit=lambda: None,
        refresh=lambda _message: None,
    )
    user = SimpleNamespace(id=uuid4(), full_name="Presenter")
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: document)
    monkeypatch.setattr(collaboration, "_can_control_reading", lambda *_args: False)
    data = collaboration.SharedReadingAnswer(
        question="What does this clause mean?",
        answer="It explains the agreed duty.",
        sources=[{
            "document_id": str(document.id),
            "filename": "agreement.pdf",
            "page_number": 2,
            "excerpt": "The parties agree...",
        }],
    )
    monkeypatch.setattr(
        collaboration,
        "_shared_answer_view",
        lambda message: {"question": message.question, "answer": message.answer},
    )

    result = collaboration.share_reading_answer(session.id, data, user, db)

    assert result == {"question": data.question, "answer": data.answer}
    assert saved_messages[0].sources[0]["filename"] == "agreement.pdf"
    assert saved_messages[0].sender_user_id == user.id
    assert session.expires_at > now + collaboration.timedelta(hours=23)


def test_shared_answer_rejects_sources_from_another_private_document(monkeypatch):
    document = SimpleNamespace(id=uuid4())
    now = collaboration.datetime.now(collaboration.timezone.utc)
    session = SimpleNamespace(id=uuid4(), document_id=document.id, expires_at=now + collaboration.timedelta(hours=1))
    db = SimpleNamespace(get=lambda *_args: session, commit=lambda: pytest.fail("must not save an unrelated source"))
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: document)
    data = collaboration.SharedReadingAnswer(
        question="What is in this source?",
        answer="A private detail.",
        sources=[{
            "document_id": str(uuid4()),
            "filename": "private-file.pdf",
            "page_number": 1,
        }],
    )

    with pytest.raises(HTTPException) as error:
        collaboration.share_reading_answer(session.id, data, SimpleNamespace(id=uuid4()), db)

    assert error.value.status_code == 422


def test_shared_answers_are_returned_oldest_first_for_live_readers(monkeypatch):
    session = SimpleNamespace(
        id=uuid4(),
        document_id=uuid4(),
        expires_at=collaboration.datetime.now(collaboration.timezone.utc)
        + collaboration.timedelta(minutes=5),
    )
    newer = SimpleNamespace(
        id=uuid4(),
        question="Question two?",
        answer="Answer two.",
        sources=[],
        sender=SimpleNamespace(full_name="Teacher"),
        created_at=collaboration.datetime.now(collaboration.timezone.utc),
    )
    older = SimpleNamespace(
        id=uuid4(),
        question="Question one?",
        answer="Answer one.",
        sources=[],
        sender=SimpleNamespace(full_name="Teacher"),
        created_at=newer.created_at - collaboration.timedelta(seconds=1),
    )
    db = SimpleNamespace(
        get=lambda *_args: session,
        scalars=lambda _query: SimpleNamespace(all=lambda: [newer, older]),
    )
    monkeypatch.setattr(collaboration, "_document_for_reader", lambda *_args: SimpleNamespace())

    answers = collaboration.get_shared_reading_answers(
        session.id,
        user=SimpleNamespace(id=uuid4()),
        db=db,
    )

    assert [answer["question"] for answer in answers] == ["Question one?", "Question two?"]
