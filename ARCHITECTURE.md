## 0.0.8rc2 Tandem lifecycle

The main page sends an explicit launch request to the Tandem dialog. A validated argument list is passed directly to EngineProcess. Only that child is eligible for shutdown. Connect and Connect existing use the external adapter, which holds no process handle. Both paths share the same request planner and Tandem writing options.

For managed Tandem, readiness requires a successful health check and the expected model ID. A confirmed listener mismatch or an advertised context below the requested size blocks generation. The stored launch settings describe what Clover requested. The model ID remains an alias supplied to the server.

## 0.0.6 request path

A selected profile and chat produce one read snapshot. The request planner keeps complete pairs under a fixed reply budget. Both the preview and the generation worker use that plan. The correction test supplies only constants to the same planner. A script can replace the engine through the same local HTTP interface during practice. The UI commits only a verified, completed text answer after the worker exits. The managed process and external connections have separate lifecycles.

# Clover Lab Architecture

## Product boundary

Clover Lab is an **inference instrument**. It owns models, engine adapters, runtime settings, generation settings, process/server lifecycle, telemetry, benchmark records and comparisons.

It deliberately does not own resident identity, continuity, initiative, autonomy or long-lived conversational personhood. Keeping that boundary hard is what allows Clover to stay small and dependable.

## Dependency direction

```text
UI
 ↓
normalized Clover models/settings
 ↓
InferenceBackend adapter
 ↓
engine executable / server protocol
```

The UI must not construct llama.cpp commands, vLLM flags, FreeToken arguments, etc. Backend-specific translation belongs in the adapter.

## Backend contract

Every backend starts with the same minimum contract:

- `probe()` — is it available, where, and which version?
- `compatible(model)` — can this backend consume this model record?
- `build_launch_spec(model, runtime)` — translate normalized settings into a process launch.
- endpoint helpers — health/chat/metrics locations for server-style engines.
- `build_chat_payload(...)` — translate normalized generation controls into the backend protocol.

Not every backend must expose every Clover control. Unsupported controls should be disabled, omitted, or reported—not silently guessed.

## Current reference backend

llama.cpp is the reference adapter because it gives Clover a broad GGUF baseline and exposes a server protocol with health, OpenAI-compatible chat, metrics and low-level runtime controls.

The adapter probes the selected executable's own help text. Optional launch flags that build does not advertise are omitted. This is preferable to coupling Clover to one moving llama.cpp release.

## Process ownership

Clover launches a backend as an owned child process and captures stdout/stderr. Closing or unloading Clover terminates that owned process. Clover must not kill unrelated inference servers discovered elsewhere on the machine.

Future remote/external-server adapters should be explicitly marked as **attached**, not owned.

## Model records

The scanner produces a format-neutral `ModelRecord` rather than handing raw paths directly to the UI. Current formats:

- GGUF
- Hugging Face/Safetensors directories

Future metadata readers can enrich the same record with architecture, parameter count, quantization, modalities, native context and backend compatibility without changing UI semantics.

## Normalized vs engine-specific controls

Clover should have two layers of controls:

1. **Normalized controls** — context, temperature, top-p, seed, reasoning mode, etc.
2. **Engine-specific advanced controls** — only shown when that adapter exposes them.

This avoids the false promise that two differently named backend settings are necessarily identical while still enabling controlled comparisons when they genuinely are comparable.

## Run records

Every benchmarkable generation can produce a self-contained JSON record containing:

- model identity/format/path
- backend identity/version
- runtime settings
- generation settings
- input/output/reasoning
- request timing/token report
- hardware snapshot
- GPU sample

The JSON record is the durable source for future comparison views. The UI should never make a benchmark chart from values that were not recorded with the run.

## Gate before backend #2

Do not add a second embedded backend until a real Windows/NVIDIA test proves:

1. model scan
2. executable discovery/browse
3. load
4. health transition to Ready
5. streaming generation
6. reasoning stream when applicable
7. stop generation
8. metrics capture
9. run-record save
10. unload / app close without orphan process

Once that gate passes, the second adapter tests whether the abstraction is real rather than theoretical.
