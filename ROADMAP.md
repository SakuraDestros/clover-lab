## 0.0.8rc2 checkpoint

The main page now launches Tandem directly or attaches to an independently started server. The next milestone is a native Windows start, reply, stop, restart and close with the existing Qwen4 GGUF. Verify that disconnecting from an external process never unloads it.

The [earlier Windows writing comparison](VERIFICATION.md) supports keeping Brief plan available. Repeat warm paired runs in both orders before revisiting the default. Keep the writing choice explicit and retain first-answer timing.

## 0.0.7rc1 checkpoint · historical

The 0.0.6.post1 Windows session completed all three live correction cases with Qwen4 and recovered after an interrupted story. A long wait for the first line of a story motivated the writing controls. No exact thinking-token count was captured for the interrupted run.

Next, compare writing quality and time to first visible text with the same loaded model. Keep launch and connection separate if adding a Tandem launcher later. Attached servers belong to the external program.

## 0.0.6 checkpoint · historical

The next useful measurement is a Windows run of the same correction test under a known local engine, with stop, retry, fresh history and comparison checked first. Keep engine ownership explicit. Consider additional benchmarks after the result format and session budgets hold up on device.

> 0.0.5: attach-only Strata/generic API, UI fixes, local card import/export and sequential saved-run comparison implemented as a candidate. Next: exact-device qualification, then consider managed CLI lifecycle and opt-in summarization. The original roadmap below is historical.

# Clover Lab Roadmap

## 0.0.3 — first hardware-validation build

- llama.cpp owned process lifecycle
- GGUF inference
- streaming chat + reasoning stream
- health states
- runtime/generation controls
- metrics + NVIDIA telemetry
- automatic run records
- named presets
- Windows setup/test helpers

**Exit gate:** complete one clean load → generate → stop → unload cycle on a real Windows/NVIDIA system.

## 0.0.3 — stabilize the reference backend

Driven by the first hardware report:

- repair any llama.cpp version/flag differences
- improve load failure diagnostics
- validate cancellation behavior
- validate metrics/timing fields across at least two model families
- add explicit engine-specific advanced-argument escape hatch
- add record browser inside Clover
- protect controls that cannot change while an engine is loaded

## 0.1 — second backend + proof of abstraction

Choose the second backend based on practical value after llama.cpp works. Strong candidates:

- ExLlamaV3 for NVIDIA consumer-GPU safetensors/EXL3 work
- Transformers for the broadest Hugging Face baseline
- FreeToken if MoE heterogeneous inference is the immediate research target

The goal is not backend count. The goal is proving that one UI/record format can compare two genuinely different inference stacks without backend logic leaking into the UI.

## 0.2 — benchmark workspace

- repeat N runs
- warmup policy
- fixed-prompt suites
- deterministic/fixed-seed modes where supported
- TTFT / prompt tok/s / generation tok/s
- VRAM / RAM / GPU utilization / power
- output hashes and text diffs
- compare two or more recorded runs
- export JSON/CSV

## 0.3 — broader engine laboratory

- vLLM through WSL/Linux or attached server
- FreeToken
- additional llama.cpp variants such as ik_llama.cpp when useful
- external OpenAI-compatible server adapter
- adapter capability matrix
- per-engine install/discovery helpers

## Later

- multimodal capability records
- speculative decoding experiments
- draft-model pairing
- LoRA experiment controls
- multi-GPU topology controls
- automated benchmark suites
- standalone packaged Windows build
- optional backend download/update manager

A feature belongs in Clover only if it improves local inference experimentation, repeatability, observability or engine interchangeability.
