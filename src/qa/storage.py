import os
from pathlib import Path

from qa.config import ROOT


def put(key: str, data: bytes, content_type: str) -> str:
    """Store an artifact under `key`; returns the key.
    ponytail: local-dir fallback until the S3 bucket exists in week 3."""
    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        import boto3

        boto3.client("s3").put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
        return key
    path = Path(os.environ.get("QA_LOCAL_STORAGE", ROOT / "out" / "storage")) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key
