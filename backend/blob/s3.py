"""S3-compatible blob store. Works against AWS S3, Cloudflare R2, and MinIO.

Connection parameters (endpoint, bucket, access_key, secret_key, region) are
passed explicitly so the same driver class is reused by open_store() from a
URL and by tests that want to talk to MinIO directly.

Keys map to S3 object keys 1:1. No path-traversal validation is needed — S3
keys are opaque strings.
"""
from __future__ import annotations

from typing import Optional


class S3BlobStore:
    def __init__(
        self,
        *,
        endpoint: Optional[str],
        bucket: str,
        access_key: str,
        secret_key: str,
        region: str = "auto",
    ):
        import boto3
        from botocore.client import Config

        self.bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
        )

    def put_bytes(self, key: str, data: bytes) -> str:
        self._client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return key

    def get_bytes(self, key: str) -> bytes:
        resp = self._client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def delete(self, key: str) -> None:
        # S3 delete is idempotent — no error on missing keys.
        self._client.delete_object(Bucket=self.bucket, Key=key)

    def path_for(self, key: str) -> str:
        raise NotImplementedError(
            "S3BlobStore is not filesystem-backed — use get_bytes + StreamingResponse "
            "for audio streaming."
        )
