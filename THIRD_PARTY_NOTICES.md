# Third-party notices

## VoxCPM and VoxCPM2

- **Source:** OpenBMB, [VoxCPM GitHub repository](https://github.com/OpenBMB/VoxCPM) and [official VoxCPM2 model card](https://huggingface.co/openbmb/VoxCPM2).
- **Python package:** [`voxcpm==2.0.3`](https://pypi.org/project/voxcpm/2.0.3/).
- **Model revision used by this project:** `7936080b41163874f38610f46f438e2c0757f9fd`, recorded in `configs/models.lock.yaml`.
- **License:** Apache License 2.0, as declared by the official model card and package metadata. The license permits use subject to its terms; retain the upstream license and notices when redistributing model files or modified source.
- **Attribution:** OpenBMB, “VoxCPM2: Tokenizer-Free TTS for Multilingual Speech Generation, Creative Voice Design, and True-to-Life Cloning.” The upstream repository requests citation of its VoxCPM technical report; see its README for the BibTeX entry.
- **Language support:** the official model card lists Polish among the 30 supported languages. This project uses the official multilingual VoxCPM2 checkpoint; no separate Polish checkpoint is added.

The model files are downloaded by the user into local application data and are not included in this repository. See the upstream repositories for the full license text and any notices distributed with a downloaded snapshot.

## Seed-VC

- **Source:** [Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc), archived by its maintainer on 2025-11-21.
- **Source revision:** `51383efd921027683c89e5348211d93ff12ac2a8`; `scripts/setup-seedvc.ps1` downloads this exact source archive outside Git.
- **License:** GPL-3.0. The complete upstream `LICENSE` file is retained in the downloaded source tree; no upstream implementation files are copied into this repository.
- **Inference entry point:** upstream `app_vc.load_models()` and `app_vc.voice_conversion()`, adapted through the isolated worker in `engines/seed_vc/worker.py`.
- **Seed-VC checkpoint and config:** `Plachta/Seed-VC`, revision `257283f9f41585055e8f858fba4fd044e5caed6e`, GPL-3.0.
- **Whisper-small content encoder:** `openai/whisper-small`, revision `973afd24965f72e36ca33b3055d56a652f456b4d`, Apache-2.0.
- **BigVGAN v2 vocoder:** `nvidia/bigvgan_v2_22khz_80band_256x`, revision `d7b6990ac772ed0ebd93f814912b0027629a7978`, MIT.
- **CAMPPlus speaker encoder:** `funasr/campplus`, revision `e4b6ede7ce16997aff4ae69fbca1f0175e2afede`, Apache-2.0.
- All revisions are pinned in `configs/models.lock.yaml`. Checkpoints and source are downloaded outside Git. Their licenses apply independently; the Seed-VC source/checkpoint's GPL-3.0 terms are especially relevant to publication and distribution of a combined application. This project makes no claim that the full application may be distributed under an arbitrary license. Review GPL-3.0 obligations and compatibility before distributing binaries or a combined work; this notice is not legal advice.

The upstream code/config and Seed-VC checkpoint are GPL-3.0; Whisper-small and CAMPPlus are Apache-2.0; BigVGAN is MIT. Keep the upstream license/attribution files with the corresponding local assets when redistributing them.

## Runtime libraries

The web client and Python runtime use the pinned versions recorded in `apps/web/package-lock.json`, `services/api/requirements.txt`, and `engines/voxcpm/requirements.txt`. Those packages retain their own licenses and notices as published by their respective maintainers. The setup process installs them into local dependency directories; it does not vendor their source into this repository.

Seed-VC's isolated environment also installs `descript-audio-codec==1.0.0` (MIT), which provides the `dac` module imported by the pinned upstream `modules.length_regulator` implementation.

The API installs `imageio-ffmpeg==0.8.2` to provide an FFmpeg executable for decoding compressed audio uploads on Windows. The package wheel includes an FFmpeg binary; review the binary's included license/configuration and preserve its notices when redistributing an application that bundles it.
