# Detector model card

| Attribute | Classical detectors | Optional YOLOX-s |
| --- | --- | --- |
| Purpose | Generate candidate foreground boxes in a static view | Generate pretrained person boxes |
| Methods | Adaptive MOG2, MOG2 frozen after 10 frames, or first usable image reference | OpenCV Zoo YOLOX-s, pretrained and not fine-tuned on CV-02 |
| Weight identity | No weights | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`, ONNX |
| License | OpenCV with authored synthetic fixture data | Apache-2.0 [OpenCV Zoo model](https://huggingface.co/opencv/object_detection_yolox) |
| Processing | CPU, BGR, close and open foreground mask, contour size and brightness/global gates | CPU OpenCV DNN, 640 px BGR letterbox, score .30, NMS .45 by default |
| Training and quality | No project training. See per-scene [evaluation](../evaluation/results/results.md). | No project training. Synthetic figures are a domain gap. |
| Failure | Merged boxes, light changes, absorption, wrong initial reference | Misses or unstable IDs in the synthetic domain and slower processing on CPU |
| Escalation | Inspect freshness and review the annotated scene against truth | Weights must pass size and SHA-256 checks. Use classical options when unavailable. |

[Dataset register](dataset-register.md). Scope is a single synthetic checkout view. The output cannot support identity, demographics, employee ranking or payment status. Confidence scores are uncalibrated.


## Measured finding

On the tuning stationary clip with the same every-fourth-frame schedule, YOLOX-s gave 1.6809 people MAE and 1.2% approximate box recall. Frozen motion gave 0.8372 people MAE and 56.5% recall. p95 was 188.416 ms vs 3.842 ms in that comparison. This is a result on drawn figures and the sampled configuration. See [comparison JSON](../evaluation/results/model-comparison/results.json) for source hashes and conditions.

## Frozen motion with exposure correction

This optional detector estimates a single brightness multiplier from the median ratio of a 32 × 18 grayscale tile grid to the first sufficiently bright frame. It accepts a gain between 0.45 and 1.55 when at least 70% of grid cells agree within eight corrected gray levels, then runs the same frozen MOG2 detector on the corrected image. Dark or inconsistent scenes are marked unavailable before they update the model. Calibration needs an empty, static view. Strong local lighting changes, clipping, occlusion and changes in camera position can still make observations unavailable or inaccurate.

On the new development scene both variants measured 0.000 people MAE. Coverage rose from 16/21 to 20/21 and CPU processing p95 rose from 4.518 ms to 5.840 ms. The candidate retained one till arrival and one eligible dwell sample. [Paired development evidence](../evaluation/results/exposure-development/results.md).
