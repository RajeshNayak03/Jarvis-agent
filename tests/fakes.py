"""Stand-ins for the real model, so tests are fast and repeatable."""

import copy

from researchai.llm import LLMReply, ToolCall


class FakeLLM:
    """Gives prepared replies and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.received = []
        self.tools = []

    def chat(self, messages, tools):
        self.received.append(copy.deepcopy(messages))
        self.tools.append(tools)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMReply(reply) if isinstance(reply, str) else reply


def asks_for(name, **arguments):
    """A reply in which the model requests one tool."""
    return LLMReply("", [ToolCall(name, arguments)])


TOPICS = ("refund", "leave", "solar")


class FakeEmbedder:
    def __init__(self):
        self.texts = []

    def __call__(self, texts, query=False):
        if not query:
            self.texts += texts
        vectors = []
        for text in texts:
            hits = [float(topic in text.lower()) for topic in TOPICS] + [0.0]
            hits[-1] = float(not any(hits))  # everything else
            length = sum(hits) ** 0.5
            vectors.append([hit / length for hit in hits])
        return vectors
