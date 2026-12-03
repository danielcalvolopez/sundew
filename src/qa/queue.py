"""SQS run queue. Locally SQS_ENDPOINT points at ElasticMQ; on AWS it is unset and boto3 uses the real service."""

import os
from functools import cache
from uuid import UUID

import boto3


@cache
def _client():
    endpoint = os.environ.get("SQS_ENDPOINT")
    if endpoint:  # ElasticMQ ignores credentials but boto3 insists on having some
        return boto3.client("sqs", endpoint_url=endpoint, region_name="us-east-1",
                            aws_access_key_id="local", aws_secret_access_key="local")
    return boto3.client("sqs")


def _url() -> str:
    return os.environ["SQS_QUEUE_URL"]


def send_run(run_id: UUID) -> None:
    _client().send_message(QueueUrl=_url(), MessageBody=str(run_id))


def receive(max_messages: int = 1, wait_seconds: int = 20) -> list[tuple[UUID, str]]:
    resp = _client().receive_message(QueueUrl=_url(), MaxNumberOfMessages=max_messages, WaitTimeSeconds=wait_seconds)
    runs = []
    for m in resp.get("Messages", []):
        try:
            runs.append((UUID(m["Body"]), m["ReceiptHandle"]))
        except ValueError:
            delete(m["ReceiptHandle"])  # a malformed message can never succeed; drop it instead of crashing
    return runs


def delete(receipt: str) -> None:
    _client().delete_message(QueueUrl=_url(), ReceiptHandle=receipt)


def extend(receipt: str, seconds: int) -> None:
    _client().change_message_visibility(QueueUrl=_url(), ReceiptHandle=receipt, VisibilityTimeout=seconds)
