# Clover Lab 0.0.4 — Qwen4 and lightweight chat candidate

December 8, 2026 | source candidate, not Windows/GPU-qualified

## Lineage
Source: archived `clover-lab-v0.0.3.zip`, SHA-256
`30ac507a8c5248756594d397ef331e5c471d15c759f37c146bbe13ae5d9637af`.
The original 12 tests passed before editing. This separate package preserves that archive.

## What changed
- Complete standard five-digit split GGUF sets are grouped into a single selectable model; incomplete sets are skipped. Size sums the main shards only; separately named Engram/MTP/mmproj files are excluded from the main model list (filename heuristic, not tensor inspection).
- llama.cpp options: single server slot by default, partial CPU MoE layer count, external Engram/PLE shard file, lazy loading mode, optional built-in MTP draft count. The newer optional flags depend on the selected executable's advertised help; omitted options are shown in the Raw Command panel. The preview is not a guarantee of model compatibility. All CPU MoE takes precedence over partial offload. Existing presets keep their earlier fields and get new defaults.
- Chat & Characters manager: local SQLite profiles and chat history; editable character prompt and memory/recap, new/delete, reopen, branch, retry last turn on a new branch. Character notes apply only to that character; recent history is scoped to the selected chat. One-shot mode is retained. No reasoning traces are inserted into chat memory. Cancelled/failed/unconfirmed responses are not committed to saved chats. Saved-chat turns do not additionally create one-shot benchmark JSON records.
- Existing auto-record setting still governs one-shot benchmark JSON and may include private prompt/output. Disable if not wanted. Records now capture launch settings and exact submitted messages, instead of potentially changed UI selections. These are ordinary local files, not encrypted. Deleting a chat does not erase earlier independent JSON records, backups or logs. Diagnostic exports exclude chat DB and run records, but engine logs and paths should be reviewed before sharing.
- History context budget uses a conservative character estimate, not an actual tokenizer; long profiles, unusual tokenization, or large current prompts may overflow a model context. Memory notes are manual, not extracted automatically. Branches share current character notes rather than frozen historical notes.
- No Hearth imports, identity/authority systems, cloud sync, scheduling, or autonomous execution. No model weights or executable bundled.

## Recommended first Windows test
1. Extract into a NEW directory. Do not overwrite the existing install or Hearth. Existing Clover QSettings and local data are shared with prior Clover versions; back up `%LOCALAPPDATA%\CloverLab` before testing if it exists. The new SQLite file is additive. To isolate testing, use a separate Windows account; no portable-profile switch is implemented.
2. Run `SETUP_WINDOWS.bat`, then `RUN_CLOVER_WINDOWS.bat`. Keep the console/self-test report. Check System / Clover Doctor.
3. Select a recent Qwen4-compatible CUDA llama-server build separately. Official support: https://huggingface.co/blog/qwen4 ; runtime documentation: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md . Choose the binary with its matching dependencies; do not copy DLLs over an existing engine folder. Check actual version/help.
4. First use a known-good small GGUF and an unused port (e.g. 8081 if Hearth uses 8080). Verify scan, select, load, health, stream, stop, generate again, metrics, unload, process exit and VRAM release. No concurrent Hearth generation. Do not proceed if host stability or resource release is uncertain.
5. Only then choose a Qwen4 GGUF from https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF or a compatible conversion. Download all required main shards and any separately required matching Engram file; do not assume different quantizations' auxiliary files are interchangeable. Start with 8192 context, one slot, modest batch, MTP disabled and appropriate CPU expert offload. Specify external PLE file only when that distribution requires it. Review Raw Command and memory use before launch. A 16 GB GPU cannot be assumed to fit the whole 35B model; use the 64 GB host RAM and adjust after observing load. Avoid simultaneous streaming/gaming in the first tests.
6. Chat test: create two characters with distinguishable fictional facts, create one chat per character, generate, reopen, branch, retry, delete disposable chat, and verify the other character's facts are not injected. Compare a one-shot prompt. Close and restart. Confirm stopped generations are not saved and no chat database is included in diagnostics.
7. Record exact binary version, model filenames/quant, startup log, RAM/VRAM peaks, TTFT, throughput, stop/restart/unload receipts, and any failures. Use a short, harmless prompt. Test MTP and lazy settings separately only after the baseline succeeds.

## Verification and remaining work
16 core tests pass in the development environment; Python source compilation passes. New tests exercise SQLite scope, restart, notes, context budgeting, branching/deletion, split detection and advertised flag checks. PySide6 is absent here, so actual Qt GUI behavior has not been exercised. No real llama-server, GGUF weights, Windows process management or CUDA inference tested. This is a source candidate; not a claim that Qwen4 is qualified on the host.

Deferred to a later checkpoint: automatic summarization and exact token-budget accounting; character card import/export; opt-in memory toggles beyond manual notes and one-shot mode; reusable benchmark suites and side-by-side model comparison; Strata adapter. The project index requires the original llama.cpp lifecycle to pass on real hardware before a second backend is integrated. Preserve this gate, and do not add Hearth resident features.
