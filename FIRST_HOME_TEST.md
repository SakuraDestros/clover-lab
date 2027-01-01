**Historical procedure.** Start this candidate with [the current launch instructions](README.md) and [Windows checks](VERIFICATION.md).

# Clover Lab — First Home Test

This test is intentionally narrow. The goal is to prove one complete llama.cpp lifecycle before adding more engines.

## 1. Install

Double-click `SETUP_WINDOWS.bat`.

Expected result: the installer finishes with the core test suite passing and Clover Doctor printing a hardware/backend diagnostic report.

## 2. Launch

Double-click `RUN_CLOVER_WINDOWS.bat`.

Expected result: Clover opens as a desktop window. No inference process should start by itself.

## 3. Point Clover at llama.cpp

In **Engine & Runtime**, use **Backend executable → Browse** and select your current `llama-server.exe` if Clover did not already find it on PATH.

Clover remembers this path on future launches.

## 4. Scan models

In **Model Library**, choose the folder containing your GGUF models and click **Scan**.

Select a small, known-good GGUF for the first test. Do not make the first launch a huge MoE stress test; we want to distinguish app bugs from resource-limit behavior.

## 5. Start conservatively

Suggested first settings:

- Context: `8192`
- Threads: `Auto`
- Batch: `2048`
- uBatch: `512`
- GPU layers: `auto`
- Flash Attention: `auto`
- KV K/V: `f16`
- CPU MoE: off unless the test model needs it
- Reasoning: `auto`

Click **Load Engine**.

Expected state progression:

`Starting` → `Loading model…` → `Ready`

The **Engine Log** tab should show llama.cpp output during startup.

## 6. Generate

Use a tiny deterministic-ish test prompt, for example:

> In exactly three short bullet points, explain why leaves look green.

For the first run, leave the generation defaults alone and click **Generate**.

Expected results:

- Text streams into **Response**.
- Parsed thinking/reasoning, when the model/server emits it separately, streams into the reasoning box.
- The run status reports available TTFT / prompt tok/s / generation tok/s / token counts.
- GPU utilization, VRAM and power appear in the header when `nvidia-smi` provides them.
- The System tab receives backend metrics.
- A JSON run record is saved automatically to Clover's local data directory.

## 7. Stop and unload

Try **Stop** during one generation. Then try **Unload**.

The inference server should terminate and Clover should remain open.

## What to send back if something fails

The most useful evidence is:

1. A screenshot of Clover.
2. The visible **Engine Log** text around the failure.
3. The output from `CHECK_CLOVER_WINDOWS.bat`.
4. Which GGUF and llama.cpp build you selected.
5. Preferably, use **System → Export Diagnostics…** and attach the generated ZIP. It intentionally excludes your prompts, generated responses and saved run history by default.

Please do not reinstall or randomly change many settings before capturing the first failure; a clean failure is much easier to diagnose.
