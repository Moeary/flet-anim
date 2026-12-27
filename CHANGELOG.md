# Changelog

## 0.9.0 · Desktop runtimes and live wallpapers

Install with `python -m pip install --upgrade flet-anim`. On supported systems, pip selects a desktop wheel containing the native runtimes and sample assets. Try `flet-anim play --wallpaper --sample spine`. Press Ctrl+C to stop.

**Review the [third-party terms](https://github.com/Moeary/flet-anim/blob/v0.9.0/THIRD_PARTY.md) before downloading.** Users and developers who download, install or use the bundled components agree to their applicable licenses. Developers remain responsible for any required editor and publication licenses.

### Desktop, web and Android

- Add real-time wallpaper playback with `play --wallpaper`, `--add`, `anim.play_wallpaper(...)` and `PetMode.WALLPAPER`. Use AppKit on macOS, an Explorer desktop host on Windows, and GTK on X11 or Wayland layer-shell. Switch between wallpaper and desktop windows while retaining the running player.
- Add an experimental Android live wallpaper app with an offline Lumi sample, local ZIP import for Live2D and Spine, size and height controls, and Android's wallpaper picker. Build it separately with `pixi run --locked -e platforms android-wallpaper --sdk PATH`.
- Let Studio add a preview to the wallpaper layer and restore its layout. Set `--timeout` to allow slower renderers more time to load a desktop model without changing the deadline for later frames.
- Play an animation directly in a transparent corner window with `flet-anim play --desktop` or `anim.play_desktop(path)`. Live2D starts an available idle motion automatically. Use `--tap-action` with Live2D or Spine to play a reaction and resume the loop.
- Open one animation from a phone with `play --web` on the computer. Each browser tab gets its own timeline and touch controls. Embedded Android and iOS hosts now report unsupported desktop renderers before trying to spawn a process.

### Installation and packaging

- Let pip select a desktop wheel by name on Windows x64, glibc Linux x86_64 and ARM64, and macOS 26+ on Apple Silicon and Intel. Check `doctor` for the installed `wheel_tag`. Other platforms can fall back to the portable distribution.
- Add `platform-wheels` and `platform-check` to the locked Pixi `platforms` environment. Check binary architecture, library dependencies, notices and pip selection for Python 3.11–3.14. Platform release jobs are opt-in and test the staged wheels on each target before publication.
- Build an integrated desktop wheel with `pixi run --locked desktop-wheel`. It includes five Spine families, the Cubism bridge and Core, native notices and all 12 sample sets. pip installs the desktop, graphics, Lottie and Rive dependencies. The portable wheel and sdist stay separate.
- Show applicable Live2D and Spine terms before download and with `python -m flet_anim licenses`. Downloading, installing or using the respective runtime constitutes acceptance. Builds and playback no longer require a checkbox, terminal input or per-account file. Existing `--accept-license` invocations still work.
- Report resolved Live2D libraries and bundled samples in `doctor`. Validate the active CPU slice of universal macOS Core libraries.
- If GitHub temporarily fails to serve individual examples, try the pinned source archive once. Verify the selected files against the packaged SHA-256 manifest before writing them.

### Model playback

- Read Spine animation inputs with `await actor.get_local_pose(deform=True)`. The optional bridge query returns local bone transforms, constraints and slots in draw order. Check `info.get("local_pose")` after startup.
- Seek selected Spine overlays and the main track together with `actor.seek(t, overlays={1: t1})`. Check `info.get("seek_overlays")` for runtime support.
- Rewind the Cubism clock, breathing and physics on Live2D seeks and restarts with the updated ABI 1 bridge. Use `reset_dynamics()` independently when `info.get("reset_dynamics")` is true. Replacing a physics rig or pose releases the old one.
- Render Live2D model opacity on the finished frame, and apply standalone part curves alongside native pose groups. Read the active motion's opacity with `actor.model_opacity`.
- Play single-key Live2D curves as constant tracks. Group model, parameter and part opacity curves in runtime order and report incomplete segments before native playback. Motion files on disk stay unchanged.

### Studio and controls

- Inspect transparent PNG crops and animation first frames in Studio. Zoom, pan or play a short loop in the export dialog without changing the saved composition.
- Use `export_frame_durations()` to calculate the sample count and encoded timing before rendering. Studio uses the same calculation to estimate memory and output length.
- Preview frames while dragging `AnimationTimeline` and restore playback on release. Set `live_scrub=False` to seek only at the end of the drag.
- Step to adjacent frame boundaries with `AnimationTimeline.step(±1)`. Live2D uses the active motion's `motion_fps` when available.
- Search Live2D parameters by label or ID, enter precise values, inspect holds and release them together in `ParameterEditor`. Studio also follows the current pose, mirrors models and exports stills or clips.
- Render at independent pixel dimensions using `session(size=...)` or `export(size=...)`. Save the displayed PNG with `save_frame()`, optionally trim transparent margins and report animation export progress through `on_progress`. A cancelled encoding task now discards its staged file before it can replace an existing export.
- Apply Live2D expression changes immediately on paused frames. Anchor motion and face transitions before the first nonzero time step. Preserve pending appearance changes and explicit lip-sync values when cloning.
- Start an export at an absolute position with `export(start=...)`. Expose the actual pixel dimensions as `render_size`. Allow exports next to an explicit list of image frames while protecting the original files.
- Search action keys and labels with `ActionCatalog.search()` or `actions --search`. Results retain their playback indices. Rebinding a motion picker refreshes labels even when group indices match.
- Preserve distinct Live2D expressions with the same file stem during discovery and recognize mixed-case extensions.
- Resolve a shared Spine atlas for `-pro` and `-ess` exports when the plain atlas and its PMA variant are both present.
- Release players mounted by `page.render()` in `close_desktop()`. Abort exports if a later frame reports a renderer error.

## 0.8.0 · On-demand examples and model actions

- License FletAnim's own code, documentation and original samples under Apache-2.0.
- Example downloads now work without signing in to GitHub.
- Render Live2D through FletAnim's own bridge to the official Cubism Native Framework instead of live2d-py. Run `build-live2d --sdk PATH` once with a Cubism SDK for Native 5-r.5 or newer. Models start faster, old parameter names such as PARAM_ANGLE_X follow gaze and breathing, and live poses report draw order and visibility.
- Make Live2D an opt-in extension. Each user reads and accepts the Live2D agreements in the terminal or in the `setup_live2d()` dialog. Nothing of Live2D is downloaded, built or loaded before that.
- Remove support for Cubism 2 (`.moc`) models and the `FLET_ANIM_LIVE2D_STOCK` variable.
- Add a screen color to `set_part_color()` and `set_layer_color()`.
- Support Spine 4.3 next to 3.8, 4.0, 4.1 and 4.2.
- Report Spine event keys and Live2D motion user data through `on_animation_event`.
- Spine: combine skins, hold attachments, tint the skeleton or a slot, pose and drag bones, follow the pointer, adjust constraints and physics, control track speed, direction and additive blending, set mix defaults, and read bounding boxes and points. Atlas filter, wrap and mipmap settings now apply.
- Live2D: shuffle idle motions, respect motion priorities, seek, load or discover unlisted motions and expressions, combine expressions, drive the mouth from WAV audio, offset parameters, freeze physics, and tint the model, a Part or an ArtMesh. Motion starts report their duration and sound file.
- Mirror any frame-based player with `set_mirrored()`, read live Live2D parameter values, and keep combined skins, expressions and the new model options in saved pet layouts.
- Held Live2D parameters now apply before physics, so hair and cloth react to them.
- Show a Spine model's most complete skin when its default skin is empty, and frame it by its first pose when the setup pose is far away.
- Add a user guide and group the documentation into guides, reference and project notes. Move tools and tests under `scripts/`.
- Add a release workflow with Trusted Publishing for PyPI and TestPyPI.
- Pause a player that leaves the screen, and resume it from the same pose. A list scrolled on, another tab, a hidden parent or window used to end playback for good after ten seconds.
- Keep the skin, animation, colors, parameters and other lasting changes when a player leaves the page and returns, or when a browser reconnects. `reload()` still starts from the creation options. A finished player plays again when it returns.
- Copies of a Spine or Live2D player, pets summoned from a preview and saved pet layouts keep colors, hidden parts, held bones and parameters. `export(current=True)` renders the present look instead of the creation options.
- macOS: show a new pet only after the client has reported its position. The overlap could hide the new window again and quit its client. Set the window style before the size, so that AppKit no longer takes the height of the title bar off a new pet.
- Renderers no longer run the application's script again. A script that ends with a bare `ft.run(main)` works, and large applications start their models faster.
- Survive a system sleep on Windows. Pending frames used to time out on wakeup.
- Report a rejected command through `on_error` without ending playback. Values that cannot reach the renderer raise `ValueError` in the calling method. Commands now keep their call order.
- Restart a renderer once by itself, with the current look, if it fails after running for ten seconds, such as after a graphics driver reset.
- Escape model names that a console cannot display, such as symbols on Chinese Windows, instead of stopping `inspect --tree`.
- End `python -m flet_anim inspect` with a short message instead of a traceback when a file cannot be loaded.
- Support PyInstaller and `flet pack` with bundled hooks. Every player in a packaged application used to open the whole application again, without end.
- Keep players running while long jobs of the application occupy the threads of `asyncio.to_thread`. Spine, Live2D and Lottie used to stop with "Renderer timed out".
- Continue playback when an event handler awaits a cancelled task, and log where a failing handler went wrong.
- DragonBones: follow the official runtime where files leave out default values. Slots showed the wrong picture after a key without a value, color keys after a default one were ignored, and pivots, skews and the last key of a timeline were misread.
- DragonBones: support nested armatures, shared meshes, chained curves, bone inheritance flags, IK keys, opacity, blend modes, scaled and multiple atlases and default actions. A skin takes what it leaves out from the default skin.
- DragonBones: draw meshes two to four times faster.
- Name the control in the error about an unknown argument, such as `Gif()` instead of `Container.__init__()`.
- Show image frames that claim 10 ms or less for 100 ms, like browsers do. Many GIF files played ten times too fast.
- Keep one scale for sequences and sprite sheets whose frames differ in size. Smaller frames used to grow to the full size.
- Sprite sheets: read the `animations` of PixiJS files, name sequences of a grid with `animations` and leave out empty cells with `frame_count`.
- Reject DragonBones regions outside the texture. A damaged atlas could use up all memory.
- Explain common mistakes with a source: web addresses, missing files and the folder that was searched, texture or `.moc3` files, videos, and folders that hold a model.
- Suggest similar or available names when an animation, skin, bone, slot, motion, expression, parameter or part is unknown.
- End `build-spine` and `build-live2d` with advice instead of a traceback when CMake, a compiler or the SDK is missing or a download is damaged.
- Lottie: draw images that are separate files, WebP and GIF images, and images whose size differs from the document. They used to be invisible.
- Lottie: open archives of the official dotLottie tool that contain images.
- Lottie: draw files correctly whatever the order of their fields. Layers without the optional `ddd` field did not turn, and some files crashed the renderer.
- Lottie: log a warning and list in `info["unsupported"]` what the renderer leaves out, such as text, expressions, effects and blend modes.
- Sprite sheets: read sheets that a packing tool split into several pages, in the PixiJS and Phaser formats. Only the first page used to play.
- Say what to export when a source is an editor project, such as `.spine`, `.cmo3` or `.psd`, and name the file and frame when a damaged frame is due during playback.
- Exports limit the frame rate to what browsers show, 50 for GIF and 90 for WebP and APNG. A GIF exported at 60 fps took almost three times as long in a browser.
- Log a warning with similar names when `on_tap()` names a target that the loaded model does not have. Such taps used to do nothing.
- Accept the colors of Flet, such as `ft.Colors.RED` and `ft.Colors.with_opacity()`, and `#RGB` wherever a model takes a color.
- Find relative paths beside the main script and in its `assets` folder too, like `ft.Image` does. Applications started from another folder used to miss their files.
- Aseprite: draw tilemap layers, including flipped tiles, and support all 18 blend modes. Soft light now has the formula of the editor.
- Report a DragonBones mesh with incomplete weights at once. On Python 3.11 the player used to wait until its timeout.
- Allow PyOpenGL 4.
- Free the frame memory of players that are still open when an application exits. Python used to warn about leaked objects.
- Prevent Linux renderers from starting an application built with `flet build` while they look for GLFW.
- Support Flet's declarative components. Players and their controls used to fail with "Frozen controls cannot be updated", and one created by every render left its predecessor's renderer running. Use `ft.use_memo` to keep a player across renders.
- Show why a player stays empty when it cannot load or stops and no `on_error` handler is set. Visitors of a website only see a general message.
- Keep a player loadable after `follow_pointer()` received an unknown bone. Leaving and returning to the page used to end in an error.
- Reject missing or non-text animation, bone, slot, part and parameter names at the call, and name the unknown bone or slot in `on_error`.
- Refuse to export over a texture, atlas, sequence frame or other file that the player reads, even with `overwrite=True`.
- Suggest the Flet extra that matches the installed Flet instead of always naming 1.1.4.
- Name the model in errors about damaged files, and the signal when a native renderer crashes.
- Verify macOS companion positions against the native window, and keep pets inside their corner while scaling and restoring.
- List Live2D and Spine actions by index, stable key or native value with `list_actions()`, `.actions`, `.pairs()` and `.as_dict()`. Use `action=` at construction or `play_action()` after selection.
- Keep JSON action enumeration independent of graphics drivers, textures and motion files. Inspect binary Spine skeletons through the matching native bridge.
- Remove bundled artwork and demo projects from the portable wheel, sdist and developer kit. Existing `sample()` and `--sample` calls now need a local example directory or an explicit `examples fetch` step. Diagnostics generate their own tiny fixtures.
- Fetch selected components from a pinned GitHub commit, local tree or ZIP. Validate checksums and preserve existing edits. Add a searchable action browser and a minimal model selector.
- Add `close_desktop()` to drain players and release the last Flutter scene during desktop shutdown. Keep companion window support in the library.

## 0.7.0 · Reusable controls and desktop layouts, local preview

- Add Model snapshots, dependency checks, static Spine animation names and the JSON validate command.
- Manage named pets with PetManager, hidden startup, layout rollback and explicit cleanup errors.
- Bind tap reactions, idle loops and visible-time random motions. Restore persistent expressions separately from temporary reactions.
- Add ModelBrowser, PetController, MotionPlayer, SkinSelector, ParameterEditor, AnimationTimeline and independent subscriptions.
- Use these controls in Studio and a standalone companion app. Check the example in isolated consumer environments.
- Keep web annotations resolvable on base installs without importing the optional server.
- Render Linux models through an EGL pbuffer when X11 is absent. Provide a desktop entry point for Wayland-only Flet sessions.
- Check atlas region names, optional real model rendering, offline starter examples and the installed Studio payload.

## 0.6.0 · Desktop companions, local preview

- Add `summon()` and typed `DesktopPet` handles, with separate positions, scaling, opacity, mirroring, click-through, drag lock, hide, recovery and cleanup.
- Add a Win32 layered presenter with optional color keying and a local Flet presenter with X11 shape support.
- Add model directory discovery, independent Live2D and Spine clones, one-shot reactions, normalized gaze control and read-only pixel hit tests.
- Add the Studio pet panel, a dedicated demo and command line, plus native window and packaged app checks.

## 0.5.0 · Local preview, unreleased

- Add `inspect_model`, typed model inventories, searchable CLI lists and a reusable Flet `ModelInspector` panel.
- Read Spine JSON with the base package. Query bones, slots, per-skin attachments and current geometry from 3.8, 4.0, 4.1 and 4.2 bridges, including binary skeletons.
- List Live2D ArtMeshes independently of Parts, read display labels and optionally load setup hierarchy, render order and masks through a user-supplied Cubism Core library.
- Add pose and mesh queries, preview overlays and reversible subtree or part visibility. Existing ABI 2 runtimes continue to play. Rebuild or install the 0.5 runtime for inspection.
- Add `run_web` and `web_app` for interactive Flet Web sessions with per-page players, lossless PNG or optional WebP, reconnect handling and explicit image channel cleanup on every transport.
- Support software animation and model inventories in Pyodide. Build a local static site with a pre-rendered Spine or Live2D loop and optional read-only metadata.
- Add a browser-relative Rive asset path, dynamic and static demos, separate Pixi browser checks and a WebSocket lifecycle regression suite.

## 0.4.0 · Local preview, unreleased

- Move platform-specific Spine libraries into the independently installable `flet-anim-spine-runtime` wheel. Only the portable wheel uses the `flet-anim` name. Existing source builds and ABI 2 caches remain supported.
- Leave Flutter file ownership to official flet-rive, selected by the `rive` and `all` extras. See [migration notes](https://github.com/Moeary/flet-anim/blob/main/docs/guide/installation.md) to repair an old shared RECORD after upgrading.
- Add backend-specific JSON diagnostics, actionable macOS SDK checks and named callback snapshots. Support typed factory calls with explicit kinds.
- Serialize rapid reloads of a single view. Wait for teardown with `wait_closed()`. Recover from malformed frame requests and accept ordered image lists on reload.
- Make GIF palette and disposal behavior consistent across Pillow 11 and 13. Preserve transparent animated WebP margins. Honor dotLottie manifest order and nested image paths.
- Add installed-wheel, package coexistence, migration, README desktop, typing and distribution metadata checks.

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
