import uuid
from io import BytesIO

import boto3
from botocore.config import Config as BotoConfig

from shared.config import get_settings


def _get_client():
    cfg = get_settings()
    return boto3.client(
        "s3",
        aws_access_key_id=cfg.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=cfg.AWS_SECRET_ACCESS_KEY,
        region_name=cfg.AWS_REGION,
        config=BotoConfig(signature_version="s3v4"),
    )


async def upload_file(
    data: bytes, filename: str, content_type: str, folder: str = "uploads"
) -> str:
    ext = filename.rsplit(".", 1)[-1] if "." in filename else "bin"
    key = f"{folder}/{uuid.uuid4().hex}.{ext}"
    client = _get_client()
    client.upload_fileobj(
        BytesIO(data),
        get_settings().S3_BUCKET_NAME,
        key,
        ExtraArgs={"ContentType": content_type},
    )
    return key


async def get_presigned_url(key: str, expires_in: int = 3600) -> str:
    client = _get_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": get_settings().S3_BUCKET_NAME, "Key": key},
        ExpiresIn=expires_in,
    )
