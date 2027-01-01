## 0.0.8rc2 · Windows setup repair

The RC1 Windows run passed 150 tests and timed out in six scripted Tandem checks. The output did not capture the owning process ID. A Windows virtual environment can launch a second Python process that owns the port. A two-process simulation reproduced that ownership mismatch on Linux.

The fixture now launches the base interpreter directly on Windows with isolated standard-library imports. On timeout the affected checks show the engine state, connection label and child status. The six-second deadline, real ownership guard, model ID and context checks remain intact. No native server or GGUF is required during setup.

Extract into a fresh folder. Run SETUP_WINDOWS.bat there. Check for 157 passing tests and a completed Doctor step before trying RUN_CLOVER_WINDOWS.bat. Native Windows confirmation and real Tandem loading remain pending.

# Tandem launcher · 0.0.8rc1 verification

The base is the 0.0.7rc1 Writing ZIP with SHA-256 `71e14f3dd5342ee010b9fa769f587174e51484d2cfdaec1a368d4e4c2ad882f3`. This archive contains no local chats, credentials, server executable or model weights.

## Launcher checks

The Linux suite ran 156 tests, including the 114 inherited cases. A real child process served scripted HTTP traffic on loopback. Tests cover a busy port, explicit attachment, invalid files, missing shards, command arguments, startup cancellation, early exit, model ID mismatch, a reported context smaller than requested, Stop and retry, closing Clover, and stopping a server during a request. The test suite uses temporary files and needs no GPU or model.

An additional normal-mode check used a stand-in executable with spaces and Unicode in the file paths. It captured the arguments and working directory, opened Start Tandem from the main workbench, waited for model discovery, streamed a Brief plan request, and verified process shutdown. The Windows command shell, native Tandem binary, real GGUF loading, CUDA and memory release remain to be checked on the target PC.

### Short Windows check for this build

- [ ] Start with no other model loaded. Use [First launch with Qwen4](README.md#first-launch-with-qwen4) and confirm a single Tandem process, the expected file, port, ID, session size and margin in the engine output.
- [ ] Send a short prompt. Try **Brief plan** on a story. Press **Stop** once and retry. Check the model remains usable and only a completed reply appears in saved runs.
- [ ] Choose **Stop Tandem**. Verify the launched process exits and GPU memory is released. Reopen the launcher and verify the remembered files. Start again, then close Clover normally and check the process exits.
- [ ] Separately, attach to an independently started trusted server using **Connect existing**. Verify **Disconnect** leaves the original process running.

## Earlier Windows evidence · 0.0.7rc1

A single pair of Qwen4 bedtime-story runs used the same model alias on an already running Tandem server. Both completed with a stop finish reason.

| Writing | First answer text | Total time | Reported output tokens |
| --- | ---: | ---: | ---: |
| Default | 4.045 s | 17.235 s | 1,897 |
| Brief plan | 1.776 s | 15.237 s | 1,584 |

The first visible text arrived 2.269 seconds earlier on that Brief plan run. The answers differed in length. Neither run reported separate thinking-token usage. This pair shows why the first visible text is worth tracking. It cannot establish a typical speedup, prove enforcement of the requested 128-token allowance, or validate the new launcher.

## Request checks

- Default emits exactly the earlier chat payload. Prompt only adds a writing direction to the system message. The planner accounts for the extra input before selecting history.
- For Tandem, Brief plan adds `reasoning_budget_tokens` as a JSON integer. Write now adds `chat_template_kwargs.enable_thinking` as the boolean `false`. They are alternatives. The server may disregard them, especially if the template lacks recognized thinking boundaries.
- Preview the body before a real request. The live server decides which controls are effective. An observed count above the requested allowance, or a thinking stream on Write now, is flagged on the completed run. Missing usage data cannot establish enforcement.
- The reader accepts a separate count from `usage.completion_tokens_details.reasoning_tokens` when it is a valid nonnegative integer consistent with the reported total. It never infers a token count from elapsed time or character counts.
- Tests cover the unchanged defaults, one reply at a time, a failed request without automatic retry, a late Stop, a reported overrun, the timer, optional run history, and isolation of character notes and correction cases. Scripted responses only test the client's behavior.

Implementation references include the [Tandem chat request parser](https://github.com/ewhacc/tandem.cpp/blob/main/tools/server/server-common.cpp), [Tandem server options](https://github.com/ewhacc/tandem.cpp/blob/main/tools/server/README.md) and [Qwen4 thinking controls](https://huggingface.co/Qwen/Qwen4-35B-A3B#thinking-control). A local installation can differ. Windows and live model performance for this build remain unverified.

## Inherited Stop repair

The original Windows setup installed the packages, then passed 63 checks and failed two. Both workers were still alive after the two-second Stop deadline. One server was holding back headers and the other had paused during the body. The Python package update notice was unrelated.

On Linux, simulating a shutdown that did not wake the reader reproduced both failures at the same assertion. The repair lets the worker own its socket and check a cancellation signal during waits. It waits up to 50 milliseconds per poll while preserving the normal idle timeout. A slow stream keeps its partial lines. Cancellation closes the client connection and does not prove a remote engine has stopped computation.

The original tests are unchanged. Both failed cases passed under the same simulated conditions after the change. A separate scripted loop completed 60 stops with immediate retries while the old handlers were still waiting. The earlier live Windows session showed recovery after a stop on Repair 1. It did not measure server cancellation time.

## Evidence from the development host

The test log in [TEST_RESULTS.txt](TEST_RESULTS.txt) records the Python, pytest and Qt versions used on Linux. The Qt windows were rendered offscreen. Real loopback requests went to scripted test servers. The managed process test starts and terminates a Python stand-in for an engine. These checks cover client behavior. They establish no Windows, CUDA, throughput or live-model result.

- A fixed seed produced 3,000 mixed-language plans. 1,746 fit with full history, 464 needed older pairs omitted, and 790 stopped with required input, output and reserve over budget. The test checks whole pairs, the fixed reply cap and exact required text.
- The practice responder sends reasoning and answer fragments at separate times. The second correction case intentionally repeats the stale answer. The trial uses the same request planner and streaming client as an ordinary prompt.
- Cancellation tests cover both pending headers and a blocked body, followed by retry. The GUI tests check review before omissions, preserved originals, one successful commit after a stop, wrong or incomplete draft exclusion, export, comparison and temporary storage.
- Client compatibility requires a single text choice, an exact model ID on text-bearing frames, a non-empty final answer, a stop finish reason and a final `[DONE]`. Extra tool calls, mismatches and malformed events are rejected. Managed discovery expects a healthy server and one ID on `/v1/models`. Unusual engines may need adapter changes. Closing a request cannot prove that the external server stopped work.

## First Windows session

- [ ] Open practice from the new folder. Run the three checks. Verify owl, rabbit and unknown in order. Open the second input and confirm both 83 and 47. Stop during a second pass, then retry.
- [ ] Open **Chats & Characters**. Make a fictional character and conversation. Send once, stop a second request and retry. Only the completed retry should appear as a second exchange. Edit the character notes and compare **Review input** with **Create fresh chat**. The new preview should still contain your draft and revised note. Check that the earlier chat remains selectable.
- [ ] Close practice, start normal Clover, and connect to a single running local server. Confirm its ID, actual session size and ownership. Compare first answer time with first token time. Stop once during generation, retry and disconnect. Confirm in the owning program that disconnect left the server alone.
- [ ] Run the correction test on one live model, then save and reopen the result. Repeat on the same build before comparing with another engine. Capture engine version, quantization, slots, context, cache margin, draft settings and cold or warm state separately. Keep external settings stable across trials.
- [ ] Test managed llama.cpp with a small known-good GGUF. Verify start, discovery, streaming, cancellation, retry, actual process exit and memory release. Check the wheel controls and reopen a saved test chat. No new model download is required by Clover.

If something fails, record the build, backend, action, expected result and visible error. Remove names, local paths, keys, private prompts and replies before sharing. A whole database is unnecessary.

## Replay from source

In PowerShell with Python 3.11 or newer and installed dependencies, use the commands below from the extracted folder. Setup already runs the suite. To run again after setup use the virtual environment.

```powershell
$env:PYTHONPATH = "src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q
```

For a separate development environment, install the local project and pytest. From the source folder, run `python -m pip install -e . pytest` and `python -m pytest -q`. Run `python -m clover_lab --practice` outside an offscreen test session to see the desktop window. Python packages need network access on first setup unless already cached.
