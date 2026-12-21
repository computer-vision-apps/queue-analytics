# Deploying the public demo

You can deploy Smart Checkout Queue Analytics in public demo mode (`QUEUE_ANALYTICS_MODE=demo`) using the multi-stage [Dockerfile](../Dockerfile) and [compose.yaml](../compose.yaml). Never expose `QUEUE_ANALYTICS_MODE=local` to a public network.

## What public demo mode changes

- **One session per visitor:** The browser gets an `HttpOnly`, `SameSite=Strict` cookie, `Secure` for any non-loopback host, so a public demo must be served over HTTPS. Queues, runs, uploads, media and exports belong to that session. It ends after 30 idle minutes or 24 hours, and its data is then removed. Built-in samples are shared.
- **Uploads off by default:** Set `QUEUE_ANALYTICS_DEMO_UPLOADS=1` to accept visitor files. Without it, uploads are refused with `403 uploads_disabled` and the file control is hidden.
- **Capacity:** `QUEUE_ANALYTICS_DEMO_MAX_VISITORS` (200) and `QUEUE_ANALYTICS_DEMO_NEW_VISITORS_PER_WINDOW` (30 per network peer). Behind a reverse proxy every visitor shares one peer, so raise the second value for a busy demo, and remember that a flood of new sessions can fill the visitor limit until they expire. Worker slots, live streams and total upload slots are also shared.
- **Non-local host binding:** Allows `0.0.0.0` alongside reverse-proxy hosts (`QUEUE_ANALYTICS_ALLOWED_HOSTS`) with same-origin checks enabled.
- **No webcam capture:** Video input comes only from built-in samples, optional licensed demo clips, or bounded `.mp4` / `.webm` file uploads.
- **Short retention (30 minutes or less):** Uploaded clips, in-memory track overlays, and completed runs expire automatically within `QUEUE_ANALYTICS_DEMO_TTL_SECONDS` (capped at `1800` s) using an in-memory `tmpfs` mount so nothing persists across container restarts.
- **Abuse and CPU bounds:** Checks per-client sliding-window request limits and global upload concurrency limits before decoding uploaded video bytes, returning HTTP `429` with a `Retry-After` header. Clips default to `120` s max duration and `60` s max thread CPU time per run.
- **Permanent banner:** Every page displays a high-contrast notice reminding visitors not to upload private video.

## Measured resource needs

Measured CPU inference timings from [`evaluation/results/real-results.md`](../evaluation/results/real-results.md) on held-out real clips (`YOLOX-s` at 640x640 input with `frameStride=2` + `ByteTrack`, ONNX Runtime CPU):

- **Latency:** `75.0 ms` pooled p50, `79.3 ms` pooled p95 per processed frame step across `1164` steps on a desktop AMD64 CPU (no GPU required).
- **Recommended container resources:** `2` vCPU cores and `2 GB` RAM (`onnxruntime`, headless OpenCV, NumPy/SciPy, plus temporary decoded frame and upload buffers — no PyTorch installed).

## Local build status

> [!NOTE]
> Multi-stage `docker build` and single-container smoke checks were verified locally via WSL `Ubuntu-24.04` (`Docker 29.1.3`) on a `2` vCPU / `2 GB` limit with `--tmpfs`: `1.08 GB` non-root (`appuser`) image with zero MOT17 assets, `3.9 s` to `/health/ready`, `85.4 MiB` idle memory, and `245.6 MiB` memory during ONNX YOLOX-s inference (`/api/v1/evaluation/results`, `/api/v1/evaluation/blind-export?split=test`, and `scale_and_surge_diagram.jpg` returned `200`; `yolox_plaza_scale_miss.jpg` returned `404`). Live multi-host `docker compose up` + Caddy TLS against a public domain remains unverified until provisioned.

## Option A: Small Linux VPS with Docker Compose and Caddy (recommended)

Use this option when you want predictable CPU performance, HTTPS termination, and ephemeral `tmpfs` storage.

1. **Provision a Linux VPS** with at least 2 vCPUs and 2 GB RAM, and point a DNS `A`/`AAAA` record (for example `queue-demo.example.com`) to the server IP.
2. **Clone the repository and start the container** bound only to host port `8020` on your local machine (`127.0.0.1:8020`):
   ```bash
   git clone <repo-url> queue-analytics
   cd queue-analytics
   QUEUE_ANALYTICS_ALLOWED_HOSTS=queue-demo.example.com docker compose up -d --build
   ```
   *(For local port mapping on another host port such as `127.0.0.1:18020:8020`, include `127.0.0.1:18020` in `QUEUE_ANALYTICS_ALLOWED_HOSTS`.)*
3. **Terminate TLS with Caddy** (`/etc/caddy/Caddyfile`):
   ```caddyfile
   queue-demo.example.com {
       request_body {
           max_size 205MB
       }
       reverse_proxy 127.0.0.1:8020
   }
   ```
   Reload Caddy (`sudo systemctl reload caddy`) and verify `https://queue-demo.example.com/health/ready` returns `{"status":"ready"}`.
4. **Optional licensed demo clips:** To expose verified Wikimedia queue clips in demo mode without bundling video in Git, run `python tools/fetch_clips.py --manifest` and mount `./data/real_clips:/app/data/real_clips:ro` with `QUEUE_ANALYTICS_DEMO_CLIPS_DIR=/app/data/real_clips`. (MOT17 sequences must not be redistributed on a public demo.)

## Option B: Hugging Face Spaces (Docker SDK)

Use this option when you prefer managed hosting without maintaining a VPS:

1. Create a new Hugging Face Space with **SDK: Docker**.
2. Push the repository including `Dockerfile`. Add Space metadata in your Space's `README.md` frontmatter:
   ```yaml
   title: Smart Checkout Queue Analytics
   sdk: docker
   app_port: 8020
   ```
3. Set Space variables (`QUEUE_ANALYTICS_MODE=demo`, `QUEUE_ANALYTICS_HOST=0.0.0.0`, `QUEUE_ANALYTICS_ALLOWED_HOSTS=*`, `QUEUE_ANALYTICS_DEMO_TTL_SECONDS=1800`).
4. **Use the Space's direct address** (`https://<user>-<space>.hf.space`). The view embedded in `huggingface.co` is a cross-site frame, where the browser withholds the `SameSite=Strict` session cookie. This has not been tried on a live Space.
5. **Check CPU and memory availability before deploying:** YOLOX + OpenCV needs >=2 GB RAM and steady CPU headroom. Free `cpu-basic` Spaces can sleep cleanly or throttle under concurrent 640x640 CPU inference; select an upgraded CPU Space tier if p95 latency stays above interactive targets.
