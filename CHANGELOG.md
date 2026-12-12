# Changelog

## 0.3.0 · Desktop preview

- Support Live2D named hit areas, grouped parameter changes, normalized lip sync inputs, temporary expressions and motion replay counts.
- Add Spine animation queues, crossfades, overlay tracks, animation-change events and ABI 2 bridges for 3.8, 4.0, 4.1 and 4.2. Rebuild cached bridges after upgrading.
- Keep a real-time clock at low FPS, freeze hidden playback and report progress and loop counts. Await acknowledged poses with `flush()`.
- Honor the player's loop setting during GIF, APNG and WebP export. Allow an explicit loop override.
- Add native wheel validation, cross-platform Pixi environments, a macOS verification script and Windows, macOS and Ubuntu CI.
- Probe real framebuffers and the Live2D SDK in isolated processes. Support optional local Live2D builds for legacy GL on Linux and macOS.

## 0.2.0 · 2026-12-12 · Local preview

- Combine the three development distributions into one `flet-anim` wheel and one `flet_anim` namespace. Update imports from `flet_live2d`, `flet_spine` and `flet_model_view`.
- Select a typed player from file contents. Add optional Live2D, Spine and Lottie dependencies and a minimal Flet/Pillow installation.
- Replace the external interpreter launcher with multiprocessing and synchronized one-frame shared memory. Support Flet's embedded Windows runtime.
- Add multi-atlas Spine playback, hit tests, slot visibility, Live2D motion events, parameter overrides and Part opacity.
- Add native Rive integration, local Lottie JSON, TGS and dotLottie playback, Aseprite, DragonBones, sprite sheets, directories, GIF, APNG and WebP.
- Include twelve original example sources, command-line diagnostics, still capture, offline session export, Windows Studio and offline installation checks.

## 0.1.0 · 2026-12-12 · Prototype

Three experimental distributions shared a Flet RawImage transport for Live2D and Spine. No package was published.
