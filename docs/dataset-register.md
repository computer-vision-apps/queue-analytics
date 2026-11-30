# Dataset register

Every video source and pretrained model used for real-data evaluation or regression testing is recorded here with its license, rights, attribution, and SHA-256 digest. Third-party video files and model weights are stored locally outside Git (`data/` and `models/`).

## Real-world queue clips (Wikimedia Commons)

Fetch and verify SHA-256 digests with `python tools/fetch_clips.py`. Redistribution rules follow each file's license below.

| Clip ID | Source page | Creator | License | Allowed use | Redistribution | SHA-256 | Split |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `guatire_store_line` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Waiting_line_to_buy_toilet_paper,_in_Guatire,_Venezuela.ogv) | Wilfredor | CC0 1.0 | Any use without restriction | Yes (CC0) | `66a1ca33016afec42929908472a07921c170abce73fd2f41204ffa6e8298e91e` | train |
| `caracas_bank_queue` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Venezuelans_queuing_at_banks_in_Caracas.webm) | VOA | Public domain | Any use without restriction | Yes (public domain) | `a07e642c6da8d1532fe5f4c127fe5af0947e407974d28fcb19f4446378376441` | train |
| `nawaka_food_line` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:NaWaKa_2018_-_food_distubution_center_waiting_line.webm) | Wvdp | CC0 1.0 | Any use without restriction | Yes (CC0) | `0d88e7ac50406acb5c215f9addfbb86d6f767b970b5089a75edb6e4141c4cd44` | train |
| `flying_tiger_queue` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Jubileum_Flying_Tiger_zorgt_voor_enorme_drukte_Burchtstraat.webm) | RN7 | CC BY 3.0 | Commercial & non-commercial with attribution | Yes with attribution (`RN7, CC BY 3.0`) | `4db0393601335641ea601edc1c72b2654e7cdbdb25d240b30726f3a39a818a0f` | test |
| `tarragona_queue` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Voters_queue_in_Campclar,_Tarragona.webm) | Lluis tgn | CC BY-SA 4.0 | Commercial & non-commercial with attribution | Share-alike (`Lluis tgn, CC BY-SA 4.0`) | `c383afea712c5470b4326ffa8c64821a702d99b3e9e3a8095f26774c633309c5` | test |
| `minsk_queue_1` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Queue_1_-_Belarus,_Minsk,_Presidential_Voting_2020.webm) | Melirius | CC BY-SA 4.0 | Commercial & non-commercial with attribution | Share-alike (`Melirius, CC BY-SA 4.0`) | `ef51658e7bc3435d5017c9ed6acf8627b1066db9d6483b2a47e28f618a17f755` | test |

## MOT17 tracking benchmark (MOTChallenge)

Fetch and verify SHA-256 digests with `python tools/fetch_mot17.py`. Terms on [motchallenge.net/data/MOT17](https://motchallenge.net/data/MOT17/): **Creative Commons Attribution-NonCommercial-ShareAlike 3.0 (CC BY-NC-SA 3.0)**. Research and non-commercial use only; never redistribute raw MOT17 media in this repository. Citation: Milan et al., *MOT16: A Benchmark for Multi-Object Tracking*, arXiv:1603.00831 (2016).

| Artifact | Camera & scene | SHA-256 | Split |
| --- | --- | --- | --- |
| `MOT17Labels.zip` | Ground-truth trajectories and sequence metadata | `0aa79322e91583369f42f17c4d79a0b145380d8732487bba59272048dc82b2b9` | train / test |
| `MOT17-09-FRCNN-raw.mp4` | Static eye-level storefront entrance (Vodafone / Woolworths) | `44472faa5643b173fa9b0d4837d3018cd1f5c4a3f13ab4bc9f865cf552022f9d` | train |
| `MOT17-02-FRCNN-raw.mp4` | Static square camera outside storefronts | `d560bc50e1942d5c7335c937c8ac513aa87bb41ea51ae21fa02f661151d5a066` | test |
| `MOT17-04-FRCNN-raw.mp4` | Static elevated overhead shopping street, dense crowd | `ab0d2fc03bce5e112abe9a173de7a2d70b39875c0af3eca49d6160c6e317e495` | test |

## Staged checkout recordings

Recordings captured using [recording-protocol.md](recording-protocol.md) belong here once recorded with participant consent, stripped of audio/EXIF, and split by room.

| Clip ID | Conditions | Consent date | SHA-256 | Split |
| --- | --- | --- | --- | --- |
| *(pending recording)* | Orderly, side-exit, walk-past, overlap, stationary, low-light | — | — | — |

## Pretrained model weights

| Model | Source | License | Input | SHA-256 |
| --- | --- | --- | --- | --- |
| `object_detection_yolox_2022nov.onnx` | [OpenCV Zoo YOLOX](https://huggingface.co/opencv/object_detection_yolox) | Apache-2.0 | 640x640 BGR | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063` |

Download with `python tools/fetch_model.py`.

## Synthetic regression fixtures

Synthetic clips in `samples/` are rendered locally by `backend/src/queue_analytics/synthetic/render.py` with faceless drawn figures and zero personal subjects. They are used only as deterministic regression fixtures and do not represent real-world accuracy.
