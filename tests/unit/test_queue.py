import uuid

from qa import queue


class FakeSQS:
    def __init__(self, bodies):
        self.messages = [{"Body": b, "ReceiptHandle": f"r{i}"} for i, b in enumerate(bodies)]
        self.deleted = []

    def receive_message(self, **kw):
        return {"Messages": self.messages}

    def delete_message(self, QueueUrl, ReceiptHandle):
        self.deleted.append(ReceiptHandle)


def test_malformed_message_is_deleted_not_fatal(monkeypatch):
    good = uuid.uuid4()
    fake = FakeSQS(["not-a-uuid", str(good)])
    monkeypatch.setattr(queue, "_client", lambda: fake)
    monkeypatch.setenv("SQS_QUEUE_URL", "http://q")
    assert queue.receive(max_messages=10) == [(good, "r1")]
    assert fake.deleted == ["r0"]


def test_extend_sets_the_visibility_timeout(monkeypatch):
    calls = []

    class Fake:
        def change_message_visibility(self, **kw):
            calls.append(kw)

    monkeypatch.setattr(queue, "_client", lambda: Fake())
    monkeypatch.setenv("SQS_QUEUE_URL", "http://q")
    queue.extend("r0", 120)
    assert calls == [{"QueueUrl": "http://q", "ReceiptHandle": "r0", "VisibilityTimeout": 120}]
