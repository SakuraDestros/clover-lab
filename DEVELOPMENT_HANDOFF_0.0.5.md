# Clover Lab 0.0.5 — Strata bridge candidate

Date: 2026-12-09 (US Eastern). Source-only candidate. Parent ZIP SHA-256: `bc3022f3837be439014fb61cf62b509dad7fb801e1f3d71f9a43b4b0563dfda8`, identical to archived 0.0.4 readback. No existing installation or Hearth changes.

## First launch (Windows)

1. Close Clover 0.0.4 after unloading the model. Back up `%LOCALAPPDATA%\CloverLab` (chats, run records, presets). Preserve the old source directory. Settings in Windows QSettings are shared between versions; do not run both simultaneously.
2. Extract this archive to a new folder. Run `SETUP_WINDOWS.bat`, then `RUN_CLOVER_WINDOWS.bat`. Setup installs PySide6, psutil, pytest and runs tests. Existing data schema is unchanged.
3. Test known-good llama.cpp model first. Load, generate, Stop, generate again, Unload. Intentional unload should now say Unloaded (raw termination code retained in status). Numeric fields and combo boxes ignore mouse-wheel changes; keyboard and arrows still work. Check GGUF architecture in the model detail.
4. To return to 0.0.4, close 0.0.5 and open the earlier source folder. No database migration is required. Restore the backed-up local data only if necessary.

## Strata (local API)

Use upstream Strata Windows installer (0.2.29 released Dec 8; https://github.com/Niko1221/Strata/releases/tag/v0.2.29). It is **not included** in Clover. Strata owns installation, conversion, loading, memory, tuning, and shutdown. The local API is documented at https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md and https://github.com/Niko1221/Strata/blob/main/docs/AI_REFERENCE.md. Release notes describe the 'Use model files I have' workflow for split and external-table Qwen4 builds. Try importing your existing Qwen4 UD-IQ4_XS files; exact quant/conversion support is not verified locally, and Strata may prepare or download additional files. Do not assume a byte-identical native conversion or repeat-download avoidance.

1. Unload llama.cpp first; check GPU memory in Task Manager. Never run both Qwen4 engines at once during initial tests.
2. Open Strata, use existing files if recognized, load your text model. Set local-only server access (127.0.0.1), note the actual port (usually 8080), disable vision initially, use the smallest supported context near 8192, one slot, and default drafting first. Run a short chat in Strata itself. Keep it running.
3. In Clover choose Backend → Strata (local API), enter server port, optional API key if configured, then Connect. Clover reads `/v1/models` (auth if needed); if multiple IDs appear choose the intended one. No local GGUF selection necessary. If the server advertises its context, Clover uses that for the chat history budgeting heuristic.
4. Enter the same bunny prompt, Max tokens 4096, temperature .7, top-p .95, top-k 40; keep thinking `default` first. Click Generate. Reasoning streams separately if provided. Optional thinking level none/low/medium/high is a Strata request setting. Server owns all runtime and other sampling settings; Clover does not apply its llama.cpp CPU offload, Engram, MTP, context or KV controls to Strata. If no engine timing is supplied but completion-token usage exists, Clover labels its decode-rate estimate `est. gen`. If neither exists no rate is fabricated. For more accurate comparisons capture Strata's own metrics as well.
5. Stop cancels the client stream; server cancellation behavior is not qualified. Disconnect only detaches Clover; it does **not** unload Strata or free its GPU resources. Stop/unload in Strata before switching back to managed llama.cpp. A local API key is session-only, not in presets, QSettings or run records. HTTP requests are loopback-only, proxies disabled, redirects rejected. Do not expose a server to the LAN for this workflow.

The generic External OpenAI-compatible (local) adapter uses the same discovery and streaming flow, with portable sampling fields and usage reporting request. Some compatible servers may reject `stream_options` or use different streaming shapes; no real servers beyond the prior llama.cpp device observations have been qualified. Generic adapter is not a cloud endpoint client. Connect is a bounded synchronous probe (~3 s socket timeout), not a launcher. No managed Strata CLI integration yet.

## Other changes

- Wheel-resistant numeric and combo inputs; a Qt test is included (requires PySide6).
- Unload status distinguishes a user-requested stop from an unexpected exit; late health updates guarded by a session epoch; stale process log reader fixed. GPU sampling continues after intentional unload. Actual Windows behavior requires retest.
- Bounded little-endian GGUF v2/v3 metadata parser extracts general.architecture and native context from metadata, not filenames. Unrecognized/malformed/unsupported metadata remains unknown.
- Character cards: Chats & Characters → Import card / Export card. Clover JSON format only, text instructions and manual notes, no conversations, tools or executable code. Imports make a separate character with unique name; export explicitly includes private notes. No automatic summary generation; notes remain manually edited.
- Compare Runs tab: select two saved one-shot JSON files, compare metrics, settings, prompt and answer. Old 0.0.4 records supported; estimated rates labeled; no simultaneous engine execution. External engine run records use server model ID and omit unobserved runtime settings, path, file size. One-shot records may contain private prompts/responses. Do not share carelessly.

## Next acceptance checks

- Windows GUI startup, wheel resistance, model architecture, owned engine load/stop/unload, process and VRAM release; external backend connect/reconnect/failure/stop/disconnect; verify Strata server remains alive after disconnect.
- Real Strata generation with exact Qwen4 model, capture version/quant/context/draft/vision/slot settings, actual token counts and engine-reported speeds. Repeat matched prompts/seeds multiple times. Compare against 0.0.4 llama.cpp preliminary 40.1/44.6/47.9 t/s (24/20/18 CPU MoE), not a controlled benchmark. Current everyday recommended baseline: 20 CPU MoE, 8192 context, no MTP, 13.6 GiB post-generation VRAM. No guaranteed speedup.
- Test persisted chat history, memory isolation, restart, branching and imported cards on Windows. Manual notes and character isolation remain design defaults. No automatic summarization, background autonomy, Hearth archive synchronization or new identity machinery.

## Qualification limits

Core tests run in Linux, mock external server only. PySide6 unavailable here, so the GUI test is skipped and real Qt/Windows/CUDA/Strata inference is unqualified. Core HTTP cancellation can interrupt an active stream socket, but a server still preparing headers can take until its request timeout (120 s). External server-side cancellation is not guaranteed. No runtime binaries, models, local user data, credentials or real run history are bundled. Preserve both candidates until device qualification passes.
