# Dataset register v1

Entered before sourcing or rendering any CV-02 media, 2026-11-18 (America/Chicago).

| Source and owner | Rights and consent | Subjects and attributes | Annotation | Retention and deletion | Bias and risk |
| --- | --- | --- | --- | --- | --- |
| CV-02's deterministic renderer and authored scripts in this repository | Locally generated for evaluation. No training or external media. Project license remains an owner decision. | Faceless drawn figures. No real subjects, audio, demographics, EXIF or GPS. | Versioned scripted visible boxes and actor motion, queue membership every frame, join and departure outcomes, completed dwell. Actor references exist only in synthetic truth. | Regenerable, local-only clips excluded from Git. Manifest, seeds, checksums and script truth can be tracked. No decoded frames persisted by runs. | One renderer and fixed camera perspective. Synthetic results cannot establish real-world accuracy. Side-by-side merges, initial occupancy, camera cuts and lighting can bias the estimate. |

Tuning scenes planned for M2: orderly queue, stationary queue. Held-out condition groups reserved for M2: dense occlusion, side exit, walk-past, dim/blur, noisy, covered, empty and clip boundary/restart. Split by whole scene, never by frames. Sealed scenes will be written only after freezing counting sources at M4. Individual clip IDs, seeds, dimensions and SHA-256 belong in the generated manifest. No samples are registered for real footage.


The base manifest lists seeded clip identifiers, dimensions, frame rates, byte hashes and scripted truth files for two tuning, eight held-out and one development scene. Three further scenes were created after the counting freeze with the same authored rights and retention rules. The drawn-figure annotations determine exact scripted queue membership at each frame, with approximate box labels for detector metrics. [Base manifest](../samples/manifest.json) · [Sealed manifest](../evaluation/results/sealed/samples/manifest.json).

On November 27, 2026 the base manifest gained `development_exposure`, a 640 × 360, 252-frame clip at 12 fps with seed 2711. It uses the same locally authored renderer and rights, with no real subjects. Authored foot coordinates establish membership frame by frame. One actor disappears inside the queue and one crosses the directed till line. The full scene is assigned to development. [Scene and measurement](../evaluation/results/exposure-development/results.md).
