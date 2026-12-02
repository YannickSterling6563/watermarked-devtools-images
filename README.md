# Watermarked developer-tool images before release

I publish small developer tools alone. The image is part of the release, so its ownership mark belongs in the publish path, before a link leaves the service.

This example uses Infrai with one `INFRAI_API_KEY` and one base URL for both image processing and object storage. The same key also serves the watermarked file. The incumbent is a local Sharp/ImageMagick step; the migration keeps the decision in one Python service.

## The working path

`PublishImage` carries the source image as base64, its filename, a creator label, and the destination key. `publish_image` chooses a non-empty watermark, creates the storage bucket, calls `image.watermark`, then returns a short-lived read URL for the exact output key. The write has a deterministic request id, so a retry describes the same publish operation.

The client reads the envelope before deciding what the HTTP status means. A rejected business request becomes `InfraiError`; transport failures remain transport failures. Rate limiting waits for `Retry-After` when supplied and otherwise uses exponential backoff.

## Run the small proof

Set the key in the shell:

```sh
export INFRAI_API_KEY=your-key
python3 run_demo.py
```

The expected result is JSON containing `releases/acme-cli.png` and a signed `download_url`. The bucket is created during startup with the name `developer-images`, so a new account has an explicit setup step.

The deterministic business test is:

```sh
python3 -m pytest -q tests/test_watermark_service.py
```

It checks the input `watermark_text`: blank text becomes `developer-tools preview`, while a creator label such as `Solo Studio` is preserved.

## Cutover and rollback

1. Run the focused test and publish one internal creator image.
2. Compare the returned image and signed link with the incumbent output.
3. Switch the release job to `publish_image` and retain the old Sharp/ImageMagick command for one release window.
4. Roll back by routing the job to that incumbent command; already published links remain readable until their normal expiry.

There is deliberately no web framework here. The module is the boundary to copy into a service that already owns request handling and release records.

## Production notes: Watermarked Devtools Images

Quick start is above. For a real deployment you'll also need: The details below apply to Watermarked Devtools Images.

**Account & key**

**Watermarked Devtools Images:** The [Infrai console](https://infrai.cc) issues one key that bills every capability together — no second signup when the next feature needs storage or a cron. Account setup and limits: https://docs.infrai.cc.

**Watermarked Devtools Images: Storage**
- **Watermarked Devtools Images:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Watermarked Devtools Images:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
