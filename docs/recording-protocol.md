# Recording protocol for staged checkout clips

Use this guide when filming staged checkout queues for the evaluation set. Consistent framing makes queue-length, event, and dwell measurements trustworthy.

## Camera setup

- Mount the camera **above the queue**, angled steeply downward (45 degrees or steeper) over a table or counter acting as the till. An elevated view separates people's feet and keeps bounding boxes from overlapping.
- Keep both the **entire waiting area** and the **till line** inside the frame without panning.
- Clamp or tripod-mount the camera securely so light drift or vibration does not break motion baselines.
- Record at 720p (`1280x720`) or `1920x1080`, at 25 or 30 fps.

## Clip list (8-12 clips, 1-3 minutes each)

Cover all six conditions across separate recording sessions:

| Condition | What it tests |
| --- | --- |
| Orderly single-file line | Baseline queue length, join, till arrival, and dwell |
| People leaving before the till | Side exits (`LEFT_UNSERVED`) |
| Someone walking past without joining | Brief edge-crossing rejection |
| Crowded or overlapping line | Tracker association under occlusion |
| Person standing still for 30+ seconds | Stationary detection without background absorption |
| Low light and a sudden brightness shift | Detector stability under poor or changing exposure |

## Consent notice template

Print this notice near the filming area or read it aloud before recording:

> **Filming notice**
>
> We are recording this table and waiting area for a computer-vision project that counts how many people are in a line. Audio is stripped before storage. No names, faces, or identities are stored or tracked across videos, and raw video is kept off public repositories. By staying in the marked area you agree to appear in this test footage. Tell the camera operator at any time if you prefer not to appear and recording will stop immediately.

## Strip audio and metadata before saving

Before registering any clip, remove audio streams and embedded device metadata (such as GPS or camera serial tags):

```bash
ffmpeg -i raw-clip.mp4 -an -map_metadata -1 -c:v copy clean-clip.mp4
```

Place clips inside your local `data/staged/` directory (never commit video files to Git), record the SHA-256 digest and consent date in [dataset-register.md](dataset-register.md), export a blank template via **Download run blind template (JSON)** (or `/api/v1/evaluation/blind-export`) with **Blind review mode** enabled, and annotate per-second queue lengths plus join, leave, and till-arrival timestamps in the **Evaluation** tab without inspecting predictions first.

## Train and test split

Assign all clips from the same room or recording session to either `train` or `test`—never split adjacent frames of one clip across both sets. Freeze the test split before adjusting detector or tracker thresholds.
