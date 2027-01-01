## 0.0.8rc2 · Windows setup repair

The RC1 Windows run passed 150 tests and timed out in six scripted Tandem checks. The output did not capture the owning process ID. A Windows virtual environment can launch a second Python process that owns the port. A two-process simulation reproduced that ownership mismatch on Linux.

The fixture now launches the base interpreter directly on Windows with isolated standard-library imports. On timeout the affected checks show the engine state, connection label and child status. The six-second deadline, real ownership guard, model ID and context checks remain intact. No native server or GGUF is required during setup.

Extract into a fresh folder. Run SETUP_WINDOWS.bat there. Check for 157 passing tests and a completed Doctor step before trying RUN_CLOVER_WINDOWS.bat. Native Windows confirmation and real Tandem loading remain pending.

## 0.0.8rc1 · 30 December 2026

- Start an installed Tandem server from the main workbench. Review its exact command, select a main GGUF or the first of a split set, and optionally remember files per model profile.
- Offer Connect existing for a busy port. Keep attached servers independent. Show Stop Tandem and engine progress for servers started here.
- Verify readiness and the selected alias before enabling generation. Preserve the previous writing and correction controls and show the writing choice used for the last run.
- Added 42 tests for the launcher, settings, startup checks, streaming and shutdown. See [Verification](VERIFICATION.md) for Windows checks.

## 0.0.7rc1 · 30 December 2026

- Added optional writing controls for a single reply, including a brief planning allowance or a request to skip thinking on Tandem. The instruction-only option works across normal backends.
- Added a live wait for answer text, kept client timings after Stop, and displayed separate server-reported thinking usage when present.
- Included requested writing mode and exact outgoing messages in one-shot comparisons. Kept existing settings, storage paths, correction requests and Stop behavior.
- Use RUN_CLOVER_WINDOWS.bat for the normal app. CHECK_AND_PRACTICE.bat runs the test suite before scripted practice.

## 0.0.6.post1 • 29 December 2026

- Stop now signals the active worker. That worker checks cancellation while waiting for data, even before response headers arrive or midway through a streamed event.
- Preserved the two original Stop and retry tests and their two-second join limit. Added 21 cases covering cancellation, slow valid streams, timeouts and immediate retry.
- START_REPAIR.bat selects the repaired source in a separate folder and can reuse the 0.0.6 virtual environment without reinstalling dependencies.

## 0.0.6 candidate · 29 December 2026

- Added an isolated practice launcher, exact request review, whole-pair budgeting and a fresh chat that keeps the current draft.
- Added the three-case correction experiment, explicit JSON export and side-by-side comparison of saved sets.
- Added an attach-only Tandem profile, per-engine port and context settings, separate advertised limits and active budgets, and connection-aware controls.
- Separated first answer time from first chunk, prompt rate and decode rate. Cancelled, length-limited and unverified drafts no longer create completed records.
- Kept the existing SQLite schema and historical run reader. This candidate uses separate local data and settings and requires only the Qt Essentials distribution for the desktop UI.

## 0.0.5 — 2026-12-09 (candidate)

- Attach-only Strata and generic local OpenAI API adapters, authenticated model discovery, reasoning streams, usage-based estimated speed when native timing absent.
- Guard numeric/combobox wheel changes, distinguish intentional unload, refresh GPU telemetry, bounded GGUF metadata parsing.
- Portable text-only Clover character cards and two saved-run comparison panes.
- Preserve 0.0.4 chat schema, managed llama.cpp and local run files; no Hearth integration.
- Real Strata/Qt/Windows validation pending.

## 0.0.4 — 2026-12-08 (source candidate)

- Split GGUF grouping; optional modern llama.cpp offload, Engram, lazy loading and MTP controls.
- Opt-in saved character chats, manual memory notes, branching and retry.
- 16 core tests; GUI/Windows/CUDA unqualified. See development handoff.

# Changelog

## 0.0.3 — hardware-test candidate

### Added

- Preflight TCP-port check before launching an inference backend, so a port collision is reported directly rather than masquerading as an engine/model failure.
- `clover-doctor` diagnostics command that reports Clover/Python/package versions, platform, hardware, NVIDIA telemetry and backend probe results without starting inference.
- **Export Diagnostics…** in the System tab. It creates a compact ZIP containing diagnostics, runtime/generation configuration, selected-model metadata, raw launch command and the bounded engine log.
- Privacy-conscious support bundles: prompts, generated responses and saved run history are excluded by default.
- Windows environment check now runs Clover Doctor.
- Setup performs Clover Doctor after the core test suite.
- Diagnostics and occupied-port tests.

### Hardware gate

After this build passes setup/launch on the target Windows/NVIDIA machine, the next work should be driven by the actual first llama.cpp lifecycle rather than speculative pre-hardware features.


## 0.0.2 — pre-hardware integration build

### Added

- Real inference-engine subprocess ownership with bounded logs.
- llama.cpp health polling (`/health`) with Starting / Loading / Ready UI states.
- OpenAI-compatible streaming chat client using SSE.
- Separate response and reasoning streams.
- Generation controls: max tokens, temperature, top-p, top-k, min-p, repeat penalty and seed.
- Stop-generation path by closing the active streaming request.
- Safe engine unload with terminate/kill fallback.
- llama.cpp metrics collection and compact Prometheus parsing.
- Live NVIDIA utilization / VRAM / power sampling through `nvidia-smi`.
- Explicit backend-executable picker, in addition to PATH and `CLOVER_LLAMA_SERVER` discovery.
- Persistent model directory, engine path, theme, runtime and generation settings via Qt settings.
- Configurable local server port.
- Automatic JSON lab records containing model/backend/settings/input/output/performance/hardware data.
- Windows setup, launch, environment-check and first-test helpers.
- Named runtime/generation presets.
- llama.cpp `--help` capability probing so optional controls are only passed when the selected build advertises them.

### Validation available without target hardware

- Python compile pass for all source and tests.
- Ten pure/core/integration tests covering scanning, command translation, generation payloads, SSE parsing, metrics, process lifecycle and run-record serialization.

### Intentionally deferred

- Second inference backend.
- Cross-engine benchmark runner / comparison UI.
- Packaged standalone `.exe`.
- Automatic downloading/updating of inference engines.
- Multimodal inference.

The second backend should be added only after the first complete llama.cpp load → generate → stop → unload cycle is proven on a real Windows/NVIDIA machine.
