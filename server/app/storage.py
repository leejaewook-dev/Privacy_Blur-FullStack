"""영상 저장소: 로컬 폴더 / Amazon S3 (환경변수 PB_STORAGE로 선택).

- local(기본): 앱이 서버의 /api/uploads/local/<key>로 PUT, 결과는 /files/results/<name>로 내려받음
- s3: 앱이 S3 presigned URL로 직접 PUT(서버를 거치지 않음), 결과도 presigned GET URL로 내려받음.
  처리할 때만 원본을 서버 로컬로 받아 오고(캐시), 결과 영상은 S3에 올린다.
  원본·결과의 자동 삭제는 버킷 수명주기 규칙(deploy/aws_up.sh에서 1일)으로 처리한다.

서버(EC2)의 S3 권한은 인스턴스 IAM 역할로 받는다(접근 키를 코드·설정에 넣지 않음).
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import Request

from .config import AWS_REGION, RESULT_DIR, S3_BUCKET, STORAGE_BACKEND, UPLOAD_DIR

log = logging.getLogger("storage")

UPLOAD_PREFIX = "uploads/"
RESULT_PREFIX = "results/"
PRESIGN_SECONDS = 6 * 3600


class LocalStorage:
    name = "local"

    def presign_upload(self, key: str, content_type: str, request: Request) -> str:
        return str(request.base_url) + f"api/uploads/local/{key}"

    def exists_upload(self, key: str) -> bool:
        return (UPLOAD_DIR / key).exists()

    def local_upload_path(self, key: str) -> Path:
        return UPLOAD_DIR / key

    def save_result(self, local_path: Path, name: str) -> None:
        pass  # 이미 RESULT_DIR에 있음

    def upload_url(self, key: str, request: Request) -> str:
        return str(request.base_url) + f"files/uploads/{key}"

    def result_url(self, name: str, version: int, request: Request) -> str:
        return str(request.base_url) + f"files/results/{name}?v={version}"

    def delete(self, key: str, result_name: str | None) -> None:
        (UPLOAD_DIR / key).unlink(missing_ok=True)
        if result_name:
            (RESULT_DIR / result_name).unlink(missing_ok=True)


class S3Storage:
    name = "s3"

    def __init__(self, bucket: str, region: str, client=None) -> None:
        if not bucket:
            raise RuntimeError("PB_STORAGE=s3이면 PB_S3_BUCKET을 지정해야 합니다.")
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.s3 = client or boto3.client(
            "s3", region_name=region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        )

    def presign_upload(self, key: str, content_type: str, request: Request) -> str:
        # 앱은 같은 Content-Type 헤더로 PUT 해야 한다(서명에 포함됨).
        return self.s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": UPLOAD_PREFIX + key, "ContentType": content_type},
            ExpiresIn=3600,
        )

    def exists_upload(self, key: str) -> bool:
        if (UPLOAD_DIR / key).exists():
            return True
        try:
            self.s3.head_object(Bucket=self.bucket, Key=UPLOAD_PREFIX + key)
            return True
        except Exception:  # noqa: BLE001
            return False

    def local_upload_path(self, key: str) -> Path:
        """처리용 로컬 사본(없으면 S3에서 받아 옴). 재합성 때도 이 사본을 쓴다."""
        p = UPLOAD_DIR / key
        if not p.exists():
            tmp = p.with_suffix(p.suffix + ".part")
            self.s3.download_file(self.bucket, UPLOAD_PREFIX + key, str(tmp))
            tmp.replace(p)
            log.info("S3에서 원본 받음: %s", key)
        return p

    def save_result(self, local_path: Path, name: str) -> None:
        self.s3.upload_file(str(local_path), self.bucket, RESULT_PREFIX + name,
                            ExtraArgs={"ContentType": "video/mp4"})
        log.info("S3에 결과 올림: %s", name)

    def _get_url(self, key: str) -> str:
        return self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=PRESIGN_SECONDS)

    def upload_url(self, key: str, request: Request) -> str:
        return self._get_url(UPLOAD_PREFIX + key)

    def result_url(self, name: str, version: int, request: Request) -> str:
        # presigned URL은 매번 서명이 달라 버전 쿼리 없이도 새로 받는다.
        return self._get_url(RESULT_PREFIX + name)

    def delete(self, key: str, result_name: str | None) -> None:
        objs = [{"Key": UPLOAD_PREFIX + key}]
        if result_name:
            objs.append({"Key": RESULT_PREFIX + result_name})
            (RESULT_DIR / result_name).unlink(missing_ok=True)
        self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": objs})
        (UPLOAD_DIR / key).unlink(missing_ok=True)


_storage: LocalStorage | S3Storage | None = None


def get_storage() -> LocalStorage | S3Storage:
    global _storage
    if _storage is None:
        _storage = S3Storage(S3_BUCKET, AWS_REGION) if STORAGE_BACKEND == "s3" else LocalStorage()
        log.info("저장소: %s", _storage.name)
    return _storage


def set_storage(s) -> None:
    """테스트용."""
    global _storage
    _storage = s
