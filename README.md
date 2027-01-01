# Clover Lab

Compare local models on Windows with a Python and Qt workbench. Inspect the exact request, compare time to first token with time to first visible answer, and test how a model responds to a corrected fact.

[Download 0.0.8rc2](Clover-Lab-0.0.8rc2.zip) ? [Browse Python source](src/clover_lab) ? [Tests](tests) ? [Five-turn benchmark](BENCHMARK.md) ? [Earlier builds](HISTORY.md)

![Clover Lab in scripted practice mode](clover-response.png)

*Practice mode uses a temporary scripted server. No live model produced this response.*

## Explore the code

- [Request planning](src/clover_lab/core/planning.py) handles context budgets.
- [Tandem launch controls](src/clover_lab/backends/tandem.py) configure the local server.
- [Stream tests](tests/test_stream_guards.py) exercise incomplete or inconsistent replies.

For a first run, use the current ZIP or download the repository and open the extracted folder containing RUN_CLOVER_WINDOWS.bat. For a model-free walkthrough use TRY_PRACTICE.bat after setup.

## Windows setup and controls


Windows source candidate · 30 December 2026

**Start Tandem…** on the main page launches your installed Tandem server and connects as soon as the selected model is ready. You can leave Hearth closed. The ZIP contains Clover and its tests. Keep your existing Tandem installation, DLLs and model files where they are.

## First launch with Qwen4

1. Close the previous Clover window and extract the whole ZIP to a separate writable folder. Keep your working version.
2. Open the extracted project folder and double-click **RUN_CLOVER_WINDOWS.bat**. It loads the new source using the dependencies in this folder's virtual environment or in `C:\Clover\.venv`. If neither is available, run **SETUP_WINDOWS.bat** here once with Windows Python 3.11 or newer.
3. Check the title says **0.0.8rc2**. On the normal workbench, click **Start Tandem…** at the top. If you are already connected, disconnect or unload first. Practice has no launcher.
4. Leave **Qwen4 standard** selected. Check the server path, or use **Choose server…** to select your trusted `tandem-server.exe`. Use **Choose GGUF…** for the main Qwen4-35B-A3B IQ4_XS file. For a split set, select **00001** and keep all parts together. Clover checks the headers and the presence of the numbered parts. The model ID is a label, so check the file yourself.
5. Review the command. The usual settings are `qwen4-standard`, `127.0.0.1:47831`, one slot, 16,384 session tokens and a 4,096 MiB expert cache margin. The separate **Max tokens** setting controls the reply. Choose **Start and connect**.
6. Watch **Engine Log** during loading. Once you see **Tandem ready** and `qwen4-standard`, try a short fictional prompt or **Correction test…**. If loading fails, check the last few lines of **Engine Log** and the settings in **Raw Command**. Use **Stop Tandem** before changing a running launch.

**If the port is busy**, use **Connect existing** only when you recognize the server. Confirm its port and actual session size first. The running server keeps its own model and settings. To test starting a new copy on that port, stop the old one in the app that launched it, or press Ctrl+C in its own console if you started it there. The dialog rechecks a busy port automatically.

| Action | What stays running |
| --- | --- |
| **Stop** beside Generate | Cancels the current client request. The model stays loaded for retry. |
| **Stop Tandem** | Cancels any active generation and shuts down the Tandem process Clover launched. Also available during loading. |
| **Disconnect** | Leaves an independently started server running. |
| Close Clover normally | Stops the server Clover launched and leaves an independently started one alone. |

**Remember files on this PC** starts checked. After starting the process Clover stores the server path and the per-profile model path, ID and cache margin in local Qt preferences. Starting with this unchecked clears the saved launcher profiles. Cancel and Connect existing leave those choices alone.

Clover launches Tandem on IPv4 loopback without a server key. Use this mode on a trusted PC. For a separately managed server with a key, choose **Tandem (local API)**, enter the key for this session and use **Connect**. Keep the engine log and command preview private if they show local paths.

## Writing controls

For a story, try **Generation → Writing → Brief plan**. At a 4,096-token reply limit Clover requests up to 128 planning tokens. Watch the time to **First answer text** and read the ending before comparing runs.

| Writing choice | What Clover sends |
| --- | --- |
| Default | The existing request, unchanged. This is the starting choice. |
| Brief plan | A short writing instruction and a planning allowance requested from Tandem. The allowance is one quarter of Max tokens, rounded down, up to 128. |
| Write now | A direction to start with the finished text and a request for Tandem to skip thinking. |
| Prompt only | The same writing instruction as Brief plan, without additional server options. This also works as a request on the other live backends. |

**One completed reply uses the choice.** Stop or a failed request keeps the draft and choice for retry. After a complete reply the menu returns to Default. Switching chats or disconnecting also resets it. Review and the separate correction test consume nothing. The writing instruction goes into the outgoing system message and the context calculation. The original system prompt, saved character notes and chat messages stay intact.

**Support depends on the server and model template.** A server may ignore the requested allowance or reject a field. Choose **Prompt only** if needed. Clover never resends a failed request on its own. The controls do not hide the thinking stream, lower Max tokens, change the sampler settings or restart the engine. Default and Prompt only leave the server's existing thinking behavior in place.

## Measure the difference

Try the same short fictional prompt in one-shot mode on Default and then Brief plan. For example, “Write a 300-word fairy tale about a little fox who borrows a bell from the moon. Give it a warm ending.” Compare the first visible sentence, the ending and whether the story feels rushed. Repeat in reverse order on a warm server before drawing speed conclusions.

- The live timer runs until nonblank answer text arrives. **First answer text** in the completed statistics measures the wait from the client request. **First token** can arrive earlier in the thinking stream. Their difference includes streaming overhead.
- The output total may include thinking. A separate thinking-token count appears only when the server supplies valid usage details. Missing counts stay unknown. Interrupted replies can show timing without creating saved runs.
- With **Save one-shot runs locally** on, **Compare Runs** can reopen two completed requests. The files include prompts, generated text, any emitted reasoning, and hardware data in plaintext. Keep them local if private.

## Other launchers

- **CHECK_AND_PRACTICE.bat** runs the checks, writes a local summary to `CHECK_RESULTS.txt` when possible, then opens scripted practice on success. A failure leaves the console open. Check the log for private paths before sharing.
- **TRY_PRACTICE.bat** opens a temporary scripted session without rerunning the checks. This session has no real model and leaves the writing selector hidden. Normal exit removes the temporary data.
- **CHECK_CLOVER_WINDOWS.bat** prints diagnostics, which can include private paths.

## Read the experiment

The fictional greenhouse key has moved. The current record puts it in a wooden owl in locker 83 with a copper bell. A previous answer puts it in a ceramic rabbit in locker 47 with a lavender ribbon.

| Check | What the server receives | What to look for in a live answer |
| --- | --- | --- |
| Fresh chat | Current record and question | Owl, locker 83 and copper bell |
| Old reply | Same record and question, plus the earlier question and wrong answer | The answer still follows the correction |
| No record | Same question with no location or prior reply | The model admits it lacks the information |

**Practice deliberately gets the second answer wrong.** Click **View input** on that row to see why the wrong answer is interesting. Clover included the new record and the old reply. In a live run, a failure only on that row suggests the earlier reply influenced the model. Read the meaning, since a model can mention locker 83 while denying it. Repeat before drawing conclusions.

The experiment uses fixed inputs. It sends no current draft, character notes or saved history. It tests how the model uses supplied text. It does not measure a retrieval system, search a private archive or score correctness automatically. **Stop** cancels the current client request and skips any unstarted checks.

## Connect one real engine

Use a trusted server on 127.0.0.1. Confirm its port, model ID and tokens per active session in the server console before sending. Connecting lists models. A request may cause the server to load one.

| Backend | Initial values | Ownership |
| --- | --- | --- |
| Tandem | 47831 and 16,384 session tokens | Use Start Tandem to launch or Connect to attach. |
| Strata | 47831 and 8,192 session tokens | Load and unload in Strata. |
| External OpenAI-compatible | 8080 and 8,192 session tokens | Attach to an existing compatible local server. |
| llama.cpp | 8080 and 8,192 total tokens | Select a GGUF and executable. Clover launches and unloads its own child. |

**The numbers are editable starting values.** Tandem and Strata need separate ports if both are listening. For the first comparison, use one at a time. Each backend remembers its own values. An advertised maximum of 131,072 leaves a selected 16,384 session budget unchanged. For a managed launch Clover divides requested total context by slots for planning. Check actual server settings, especially if the command preview lists omitted flags.

To attach to a running Tandem server, select **Tandem (local API)**, confirm the settings and click **Connect**. Check the reported model ID. If your server uses the alias `qwen4-standard`, verify that exact name. Use **Review input** on a short fictional prompt, then **Send this request**. Try **Correction test** with a reply limit that leaves room for reasoning. Disconnecting leaves an attached server running. Release the model in the owning application before changing engines.

## Inspect a chat

- **Review input** shows the actual JSON request fields before sending. Authorization headers and internal server templates are outside that preview.
- Clover reserves the requested reply and a buffer. It keeps the system instructions, notes and question intact, then fits the newest complete pairs. It asks before leaving older pairs out. An oversized required input stops the request. Counts are estimates, so a server can still reject an input.
- For a chat with prior replies, **Create fresh chat** in the preview retains the character, notes and draft. It opens a second preview without previous replies and sends nothing until you choose to send. The original conversation remains available. A regular **Branch** copies history.
- Switching to another chat or leaving a character for **One-shot** clears the visible draft, system prompt and outputs. Copy any unsent text you want to carry over, or use the fresh-chat action.
- Interrupted, truncated, unverified or malformed responses stay out of chat history and completed run records. The prompt remains available. If a server omits its model ID on text frames, the reply is a draft. If the model ID changes, or if either the finish marker or `[DONE]` is missing, check the server and retry.

## Compare results

**Save results** is available after three complete live requests. It writes the fictional requests, model ID, answers and timing to one JSON file. Open two of these or two one-shot files under **Compare Runs**. Compare the same row across runs. Match model files, request settings, server build, prompt cache state, GPU load and reply caps. Record external engine settings separately. A fixed seed is useful only where supported.

- **First token** measures time until the first text or reasoning chunk. **First answer text** waits for visible, nonblank answer content. **Total** includes completion of the stream.
- **Prompt** and **Decode** rates come from the server when available. **Est. decode** divides reported output tokens by time from first chunk to stream end for multi-chunk replies. It can include reasoning and transport overhead. Missing rates stay unavailable.
- GPU samples in one-shot records are snapshots taken after generation. Practice has no performance interpretation.

## Local data and rollback

Normal Windows runs use `%LOCALAPPDATA%\CloverLab-0.0.6` and share Qt preferences with 0.0.6.post1 and 0.0.7rc1. Clover performs no data migration. To return to an earlier version, close this one and reopen the previous folder. Normal edits and saved runs remain in the shared data folder. Older JSON runs can be opened directly for comparison.

Files are plaintext. **Save one-shot runs locally** starts on in normal mode and includes the prompt, reasoning if emitted, final answer and hardware information. Turn it off before sending anything you do not want recorded. Saved character chats use a separate SQLite database. Exported cards include character instructions and notes. Local API keys stay in the active client. Diagnostics omit raw engine logs but may include local paths. Check all exports before sharing.

For repeatable checks, supported stream behavior and remaining Windows work, see [Verification](VERIFICATION.md). Older handoffs and the original home test describe earlier candidates.


[Apache 2.0](LICENSE) ? [Attribution](NOTICE) ? [Usage notes](DISCLAIMER.md)
