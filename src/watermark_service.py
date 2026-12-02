from __future__ import annotations

import json
import os
import base64
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class PublishImage:
    image_base64: str
    filename: str
    watermark_text: str
    output_key: str


@dataclass(frozen=True)
class PublishReceipt:
    output_key: str
    download_url: str


class InfraiClient:
    def __init__(self, key: str, base_url: str = "https://api.infrai.cc/v1"):
        self.key = key
        self.base_url = base_url.rstrip("/")

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            f"{self.base_url}{path}",
            data=payload,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method=method,
        )
        for attempt in range(4):
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                raw = error.read().decode("utf-8")
                envelope = json.loads(raw)
                if status == 429 and attempt < 3:
                    retry_after = float(error.headers.get("Retry-After", "0"))
                    time.sleep(max(retry_after, 2**attempt))
                    continue
                if status >= 500:
                    raise RuntimeError(f"Infrai transport failure: HTTP {status}") from error
            except URLError as error:
                raise RuntimeError("Infrai transport failure") from error
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, status)
            return envelope
        raise RuntimeError("Infrai request retry budget exhausted")

    def ensure_bucket(self, bucket: str, request_id: str) -> None:
        self._call("POST", "/storage/bucket/create", {"name": bucket, "idempotency_key": request_id})

    def delete_object(self, bucket: str, key: str) -> None:
        self._call("DELETE", f"/storage/object/delete/{quote(bucket, safe='')}/{quote(key, safe='')}")

    def delete_bucket(self, bucket: str) -> None:
        self._call("DELETE", f"/storage/bucket/delete/{quote(bucket, safe='')}")

    def watermark(self, image: str, text: str, request_id: str) -> dict[str, Any]:
        # The request_id names this publish decision; the API call is infrai.image.watermark.
        return self._call(
            "POST",
            "/image/watermark",
            {"image": {"base64": image.removeprefix("data:image/png;base64,")}, "text": text, "position": "bottom_right", "opacity": 0.72, "idempotency_key": request_id},
        )

    def presign(self, bucket: str, key: str, op: str, request_id: str) -> str:
        path = f"/storage/object/presign/{quote(bucket, safe='')}/{quote(key, safe='')}"
        envelope = self._call(
            "POST", path,
            {"op": op, "expires_seconds": 900, "response_disposition": "inline", "idempotency_key": request_id},
        )
        return str(envelope["data"]["url"])

    def upload(self, url: str, content: bytes) -> None:
        request = Request(url, data=content, headers={"Content-Type": "image/png"}, method="PUT")
        with urlopen(request, timeout=30):
            pass

    def presign_get(self, bucket: str, key: str, request_id: str) -> str:
        return self.presign(bucket, key, "get", request_id)


def choose_watermark(image: PublishImage) -> str:
    """Keep published creator images attributable without changing their filename."""
    return image.watermark_text.strip() or "developer-tools preview"


def publish_image(client: InfraiClient, image: PublishImage, bucket: str = "developer-images") -> PublishReceipt:
    text = choose_watermark(image)
    # Each invocation needs fresh idempotency keys so a retry cannot reuse an
    # expired or otherwise stale presigned URL from an earlier attempt.
    publish_id = f"publish-{uuid.uuid4()}"
    try:
        client.ensure_bucket(bucket, f"{publish_id}-bucket")
        encoded = image.image_base64
        result = client.watermark(encoded, text, f"{publish_id}-watermark")
        output = result["data"]["url"]
        output_base64 = output["base64"] if isinstance(output, dict) else str(output)
        output_base64 = output_base64.split(",", 1)[-1]
        put_url = client.presign(bucket, image.output_key, "put", f"{publish_id}-presign-put")
        client.upload(put_url, base64.b64decode(output_base64))
        url = client.presign_get(bucket, image.output_key, f"{publish_id}-presign-get")
        return PublishReceipt(output_key=image.output_key, download_url=url)
    except Exception:
        # Do not leave a partial publish behind when a later step fails.
        for cleanup in (lambda: client.delete_object(bucket, image.output_key), lambda: client.delete_bucket(bucket)):
            try:
                cleanup()
            except Exception:
                pass
        raise


def example_image() -> PublishImage:
    # A minimal 1x1 PNG keeps the documented demo self-contained and valid.
    sample = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    return PublishImage(sample, "creator-tool.png", "Acme CLI", "releases/acme-cli.png")


def main() -> None:
    key = os.environ["INFRAI_API_KEY"]
    receipt = publish_image(InfraiClient(key), example_image())
    print(json.dumps({"output_key": receipt.output_key, "download_url": receipt.download_url}))


if __name__ == "__main__":
    main()
