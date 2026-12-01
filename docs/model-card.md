# Detector model card

| Attribute | YOLOX-s (default) | Motion MOG2 & Frozen MOG2 baselines | Fixed reference baseline |
| --- | --- | --- | --- |
| Role | Pretrained person detector (COCO class 0 only) | Moving-foreground blob detector (`cv2.createBackgroundSubtractorMOG2`) | First-frame background subtraction reference |
| Weights / license | `object_detection_yolox_2022nov.onnx` (`c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`, Apache-2.0 OpenCV Zoo) | OpenCV procedural (no weights) | OpenCV procedural + optional person guard for empty calibration |
| Runtime | ONNX Runtime CPU (`onnxruntime`), 640x640 BGR letterbox, confidence `0.30` (`0.15` Pass 2 with ByteTrack), NMS IoU `0.45` | CPU OpenCV BGR morphology, area bounds, global-change & dark-frame gates | Requires empty calibration frame; refuses occupied frame 0 (`non_empty_calibration`) |
| Test-split MAE (5 clips, stride 2) | **7.08 people** (`YOLOX + ByteTrack`, `79/79` usable s) | `12.07 people` (`Motion + ByteTrack`, `72/79` usable s) | Unusable (`0/79` s when queue starts occupied) |
| Test-split Till P / R | **0.92 / 0.71** (`YOLOX + ByteTrack`) | `0.60 / 0.18` (`Motion + ByteTrack`) | `— / 0.00` |
| CPU latency (p50 / p95 ms) | `93.8 / 180.9 ms` (`16`-core AMD64 desktop CPU) | `18.0 / 49.5 ms` | `100.5 / 222.8 ms` (calibration person check) |
| Primary failure modes | Rear-row occlusion (`minsk_queue_1` `14.92` MAE), small distant plaza walkers (`MOT17-04-FRCNN`) | Camera sway (`global_change` rejects `6/7` s on `tarragona_queue`), stationary shoppers absorbed | Refuses any sequence starting with shoppers inside the scene |

## Evaluation conditions and scope

- **Real held-out test set** (`evaluation/real_truth.json`, hash `4adc497e...`, evaluated `2026-11-30 UTC`): three Wikimedia Commons queue clips (`flying_tiger_queue`, `tarragona_queue`, `minsk_queue_1`) and two MOT17 plaza sequences (`MOT17-02-FRCNN`, `MOT17-04-FRCNN`). Complete metrics live in [`evaluation/results/real-results.md`](../evaluation/results/real-results.md) and visual pixelated failure examples live under [`docs/screenshots/failures/`](screenshots/failures/).
- **Exposure-corrected frozen MOG2 baseline** (`exposure_frozen`): computes a bounded `32 x 18` tile brightness gain ratio (`[0.45, 1.55]`) on static synthetic lighting-drift fixtures before foreground subtraction. Not suitable for handheld cameras or non-empty initial scenes.
- **Out-of-scope uses:** This detector does not perform face recognition, demographic classification, identity persistence across clips, payment verification, or employee productivity scoring. Detector confidence scores are uncalibrated threshold values rather than probabilities.
