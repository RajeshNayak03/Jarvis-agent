"""RAG tests with a fake embedding model that only recognises three topics."""

import os

import pytest
from fakes import FakeEmbedder
from test_document_reader import make_pdf

from researchai.llm import LLMError, ToolCall
from researchai.main import look_in_documents, look_online
from researchai.rag import CHUNK_CHARACTERS, DocumentIndex, clean, split_text
from researchai.tools.document_search import document_search_tool
from researchai.tools.registry import ToolError, ToolRegistry


@pytest.fixture
def uploads(tmp_path):
    folder = tmp_path / "uploads"
    folder.mkdir()
    return folder


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def index(tmp_path, embedder):
    return DocumentIndex(tmp_path / "documents.db", embedder)


def ask(index, question):
    tool, args = ToolRegistry(document_search_tool(index)).prepare(
        "search_documents", {"question": question}
    )
    return tool.run(args)


def test_answer_names_document_and_page(index, uploads):
    make_pdf(uploads / "policy.pdf", "Leave is 24 days.", "Refund within 14 days.")
    (uploads / "notes.txt").write_text("Solar panels")
    index.sync(uploads)
    result = ask(index, "refund?")
    assert result.text == "[policy.pdf, page 2]\nRefund within 14 days."
    assert result.sources == ["policy.pdf, page 2"]


def test_missing_answer_is_said_clearly(index, uploads):
    with pytest.raises(ToolError, match="No documents are uploaded"):
        ask(index, "refund?")
    (uploads / "notes.txt").write_text("Solar panels")
    index.sync(uploads)
    with pytest.raises(ToolError, match=r"do not contain this.*notes\.txt"):
        ask(index, "refund?")


def test_documents_that_disagree_are_both_returned(index, uploads):
    (uploads / "old.txt").write_text("Refund within 7 days")
    (uploads / "new.txt").write_text("Refund within 14 days")
    index.sync(uploads)
    assert set(ask(index, "refund?").sources) == {"old.txt", "new.txt"}


def test_only_chosen_documents_are_used(index, uploads):
    (uploads / "old.txt").write_text("Refund within 7 days")
    (uploads / "new.txt").write_text("Refund within 14 days")
    index.sync(uploads)
    limited = index.limited_to(["new.txt"])
    assert ask(limited, "refund?").sources == ["new.txt"]
    assert limited.names() == ["new.txt"]
    assert len(index.names()) == 2  # the original is unchanged


def test_status_of_each_document(index, uploads):
    file, copy = uploads / "a.txt", uploads / "b.txt"
    file.write_text("Refund")
    copy.write_text("Refund")
    assert index.status(file) == ("waiting", "")
    index.sync(uploads)
    assert index.status(file) == ("ready", "")
    assert index.status(copy) == ("skipped", "it has the same text as a.txt")
    file.write_text("Refund, changed")
    assert index.status(file) == ("waiting", "")


def test_unchanged_documents_are_not_prepared_again(index, uploads, embedder):
    (uploads / "a.txt").write_text("Refund")
    index.sync(uploads)
    index.sync(uploads)
    assert embedder.texts == ["Refund"]


def test_changed_and_deleted_documents(index, uploads):
    file = uploads / "a.txt"
    file.write_text("Refund within 7 days")
    index.sync(uploads)
    file.write_text("Refund within 14 days, updated")
    index.sync(uploads)
    assert [p.text for p in index.search("refund")] == ["Refund within 14 days, updated"]
    file.unlink()
    index.sync(uploads)
    assert index.search("refund") == []


def test_same_text_twice_is_stored_once(index, uploads):
    messages = []
    (uploads / "a.txt").write_text("Refund")
    (uploads / "b.txt").write_text("Refund")
    index.sync(uploads, messages.append)
    index.sync(uploads, messages.append)
    assert index.names() == ["a.txt"]
    assert sum("same text as a.txt" in message for message in messages) == 1
    (uploads / "a.txt").unlink()  # the copy must take over
    index.sync(uploads)
    assert index.names() == ["b.txt"]


def test_broken_document_is_skipped_and_its_old_version_removed(index, uploads):
    messages = []
    file = uploads / "a.pdf"
    make_pdf(file, "Refund")
    (uploads / "good.txt").write_text("Leave")
    index.sync(uploads)
    file.write_bytes(b"broken")
    index.sync(uploads, messages.append)
    assert any("Skipped a.pdf" in message for message in messages)
    assert index.names() == ["good.txt"]


def test_failed_preparation_is_retried(tmp_path, uploads, embedder):
    working = [False]

    def embed(texts, query=False):
        if not working[0]:
            raise LLMError("off")
        return embedder(texts, query)

    index = DocumentIndex(tmp_path / "documents.db", embed)
    (uploads / "a.txt").write_text("Refund")
    with pytest.raises(LLMError):
        index.sync(uploads)
    assert index.names() == []
    working[0] = True
    index.sync(uploads)
    assert index.names() == ["a.txt"]


def test_links_to_other_folders_are_ignored(index, uploads, tmp_path):
    (tmp_path / "secret.txt").write_text("Refund DUMMY-SECRET")
    try:
        os.symlink(tmp_path / "secret.txt", uploads / "link.txt")
    except OSError:
        pytest.skip("Windows does not allow links for this user")
    index.sync(uploads)
    assert index.names() == []


def test_chunks_cover_everything_and_overlap():
    words = [f"word{n}" for n in range(1000)]
    chunks = split_text(" ".join(words))
    assert all(len(chunk) <= CHUNK_CHARACTERS for chunk in chunks)
    assert set(" ".join(chunks).split()) == set(words)  # nothing lost, no word cut in half
    assert chunks[0].split()[-1] in chunks[1].split()
    assert split_text("short") == ["short"]
    assert "".join(split_text("x" * 2000)).count("x") >= 2000  # no spaces at all


def test_clean():
    assert clean("A docu-\nment   with\n\n\n\nspace ") == "A document with\n\nspace"


def test_every_question_checks_the_documents(index, uploads):
    assert look_in_documents(index, "refund?") is None
    (uploads / "a.txt").write_text("Refund")
    index.sync(uploads)
    assert look_in_documents(index, "refund?") == ToolCall("search_documents", {"question": "refund?"})
    assert look_in_documents(index, "football?") is None
    assert len(look_in_documents(index, "refund " * 500).arguments["question"]) == 300


def test_invented_arguments_are_ignored(index, uploads):
    (uploads / "a.txt").write_text("Refund")
    index.sync(uploads)
    tool, args = ToolRegistry(document_search_tool(index)).prepare(
        "search_documents", {"question": "refund?", "filename": "x.docx"}
    )
    assert tool.run(args).sources == ["a.txt"]


@pytest.mark.parametrize(
    ("request_text", "reply", "searches"),
    [
        ("What is the latest news?", "", True),
        ("Search the web for my favourite band", "", True),  # the user clearly wants it
        ("Who is the mayor of Paris?", "", False),  # the model may know this
        ("Who is the mayor of Paris?", "I don't have current information.", True),
        ("Who is the mayor of Paris?", "I do not have access to that. I can search the web.", True),
        ("Who is the mayor of Paris?", "Anne is the mayor.", False),
        ("Who is the mayor of Paris?", "Anne is the mayor. Use of web_search to find more.", False),  # it answered
        ("What is my latest blood pressure?", "", False),  # personal text never goes online by itself
        ("What is my sister called?", "I don't have that information.", False),
        ("What is the latest date in the document?", "", False),
        ("Delete all files", "I cannot access that.", False),
        ("What is the current refund?", "", False),  # the document answers it
    ],
)
def test_when_the_web_is_searched(index, uploads, request_text, reply, searches):
    (uploads / "a.txt").write_text("Refund")
    index.sync(uploads)
    assert bool(look_online(index, request_text, reply)) is searches
