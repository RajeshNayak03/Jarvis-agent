import sqlite3

import pytest

from researchai.agent.policy import Decision, DefaultPolicy, ToolExecutionContext
from researchai.memory import ConversationStore, estimate_tokens, fit_context
from researchai.tools.memory_search import memory_search_tool
from researchai.tools.registry import ToolError, ToolRegistry

SYSTEM = {"role": "system", "content": "rules"}
CALL = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "x", "arguments": {}}}]}


def user(text):
    return {"role": "user", "content": text}


def tool(text):
    return {"role": "tool", "tool_name": "x", "content": text}


def tokens(messages):
    return sum(map(estimate_tokens, messages))


@pytest.fixture
def store(tmp_path):
    return ConversationStore(tmp_path / "memory.db")


def test_messages_come_back_unchanged_after_reopening(store):
    messages = [user("తెలుగు 'quotes'; DROP TABLE messages;"), CALL, tool("result")]
    number = store.save(None, messages)
    assert ConversationStore(store.path).load(number) == messages


def test_conversations_stay_separate(store):
    first, second = store.save(None, [user("one")]), store.save(None, [user("two")])
    store.save(first, [user("three")])
    assert [m["content"] for m in store.load(first)] == ["one", "three"]
    assert [m["content"] for m in store.load(second)] == ["two"]


def test_failed_save_leaves_nothing_behind(store):
    with pytest.raises(sqlite3.Error):
        store.save(None, [user("ok"), {"role": "user", "content": None}])
    assert store.recent() == []


def test_unknown_conversation_is_rejected(store):
    assert store.load(99) == []
    with pytest.raises(sqlite3.IntegrityError):
        store.save(99, [user("lost")])


def test_search_puts_best_match_first(store):
    store.save(None, [user("My favourite subject is physics"), tool("subject physics document")])
    store.save(None, [user("The subject of the email")])
    found = store.search("favourite subject?")
    assert [text for _, text, _ in found] == ["My favourite subject is physics", "The subject of the email"]
    assert store.search("%") == []


def test_memory_tool(store):
    store.save(None, [user("My name is Rajesh")])
    registry = ToolRegistry(memory_search_tool(store))
    run_tool, args = registry.prepare("search_memory", {"query": "name"})
    result = run_tool.run(args)
    assert "User said: My name is Rajesh" in result.text
    assert result.sources[0].startswith("earlier conversation, 20")
    run_tool, args = registry.prepare("search_memory", {"query": "football"})
    with pytest.raises(ToolError, match="Nothing about that"):
        run_tool.run(args)


def test_short_conversation_is_not_trimmed():
    messages = [SYSTEM, user("hi")]
    assert fit_context(messages, 1000) == messages


def test_oldest_questions_are_dropped_whole():
    messages = [SYSTEM, user("old " * 200), CALL, tool("old"), user("new"), CALL, tool("fresh")]
    original = list(messages)
    assert fit_context(messages, 150) == [SYSTEM, *messages[4:]]
    assert messages == original  # the saved history must stay complete


def test_current_question_keeps_its_newest_tool_result():
    messages = [SYSTEM, user("compare"), CALL, tool("a" * 900), CALL, tool("b" * 900)]
    fitted = fit_context(messages, 600)
    assert tokens(fitted) <= 600 < tokens(messages)
    assert fitted[3]["content"] == "[removed to save space]"
    assert fitted[5]["content"] == "b" * 900
    assert messages[3]["content"] == "a" * 900


@pytest.mark.parametrize("name", ["read_document", "search_documents", "search_memory"])
def test_continued_conversation_still_protects_private_text(name):
    search = ToolExecutionContext("s", "web_search", {"query": "x"})
    assert DefaultPolicy([user("hi")]).check(search) is Decision.ALLOW
    assert DefaultPolicy([{**tool("private"), "tool_name": name}]).check(search) is Decision.ASK_HUMAN


# Real token counts measured with qwen2.5:3b. The estimate may be up to 5% low, never more.
@pytest.mark.parametrize(
    ("text", "real"),
    [
        ("48273.91, 1048, 77.2; " * 15, 329),
        ("నా పేరు రాజేష్ మరియు నాకు భౌతిక శాస్త్రం ఇష్టం. " * 5, 354),
        ("मेरा नाम राजेश है और मुझे भौतिकी पसंद है। " * 5, 200),
    ],
)
def test_token_estimate_is_cautious(text, real):
    assert estimate_tokens(user(text)) >= real * 0.95
