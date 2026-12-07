# Demo guide

## First-time walkthrough

1. On Windows, run `start-demo.cmd` from the repository root. The first run may install dependencies. On other platforms, install the package and run `python -m neuroroute --discover --open`.
2. Select **Try 2 + 2**. The answer panel shows the result, the calculator path and zero model calls.
3. Select **Watch recorded retry**. The left side shows why the original answer was withheld. The right side shows how retrieved evidence produced a cited answer. This is a saved model run. It works while every optional provider is offline.
4. Open **Which examples can I run?** to see available text, picture, OCR and audio routes. **Load example** prepares the request and input mode. Picture and audio examples use your own PNG or short 16 kHz mono WAV. Start optional providers before launching the workspace so they are registered.

The launcher uses loopback only and checks the documented demo ports. It never downloads model weights or starts a provider. Use `start-demo.cmd --port 8767` if port 8000 is already taken. Press Ctrl+C to stop the workspace.

## Provider and repeated benchmark checks

With the single-slot llama.cpp server running Qwen2.5 0.5B on port 11436, use `python -m benchmarks.provider_smoke --port 11436` to verify an in-budget answer, refusal above the prompt budget, and provider slot release after cancelling a live stream.

With the Whisper service and short WAV fixture described below, run `python -m benchmarks.mixed --audio jfk-short.wav --repeats 3 --output mixed-local.json`. Add `--vision` with the configured SmolVLM server to include both PNG cases. The runner records per-case results and round summaries. To repeat the reference suite, use `python -m benchmarks.run --routing-only --repeats 3 --output repeated-local.json`. With the local model servers running, replace `--routing-only` with `--ports 11436 11440` to include real-model baselines.

## Parallel catalog analysis

Submit `Compare latency: relay, atlas` through the dashboard or `POST /v1/inference`. The graph opens two independent catalog lookups. The final comparison node waits for both measurements and computes the difference. The response is `relay: 18 ms. atlas: 62 ms. relay is lower by 44 ms.` and verification passes. Set the API budget to `{"tools":1}` and repeat to see controlled abstention before either lookup runs. The API regression checks the output, graph dependencies, unknown record handling and budget decision.

## Text model setup

1. Start the API and open the dashboard. Run Calculator, Catalog, and Handbook. Inspect each graph and the evidence or tool output.
2. Run Docs: unicorns. The planner revises the graph after weak or missing evidence and eventually abstains. Run a calculation with a one-unit budget to observe pre-execution rejection.
3. Select Image or Audio and submit text describing an input. The result reports modality availability explicitly.
4. Start two [llama.cpp servers](https://github.com/ggml-org/llama.cpp/releases), one per terminal. The 4B model needs a GPU with 4 GB of memory; on Windows use the Vulkan build.

~~~sh
curl -LO https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf
curl -LO https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
~~~

They are 491 MB and 2.5 GB. Their SHA-256 hashes start with `74a4da8c` and `3605803b`.

~~~sh
llama-server --list-devices
llama-server -m qwen2.5-0.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 11436 -ngl 0 -c 2048 -t 4 -np 1 --cache-ram 0
llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf --host 127.0.0.1 --port 11440 -dev Vulkan1 -ngl 99 -c 2048 -np 1 --cache-ram 0
~~~

Replace `Vulkan1` with the name `--list-devices` gives your GPU. **Without a GPU**, use the weaker 1.5B model (1.12 GB) on the same port:

~~~sh
curl -LO https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 11440 -ngl 0 -c 2048 -t 4 -np 1 --cache-ram 0
~~~

Keep the size (0.5B, 4B) in the file names: it decides each model's tier. With `--discover`, the launcher finds the ports. Otherwise set NEUROROUTE_LLAMA_PORTS=11436,11440. Before presenting, close other apps and send each model one question to warm it up. Keep the laptop on mains power: on battery a 3.4 s answer took about 20 s. Keep `--cache-ram 0` too, or llama.cpp fills the RAM with old prompts. Do not demo news or "days until" questions: the models are offline and weak at dates. Try **How many continents are there?** to see an unsure answer escalate, and **Explain why the sky looks blue…** to see a complex request start on the largest model. Run **What is the capital of France?** and inspect the model call, token usage, and verification status. Use **Run both** under **Fixed pipeline or NeuroRoute?** to compare any question with a fixed pipeline. To show recovery, stop a model server, ask three questions, watch **Model health** pause it, then restart the server. To use Ollama instead, start the runtime, install two local model tags, and set NEUROROUTE_OLLAMA_MODELS to the comma-separated tags with the smaller one first.

~~~sh
python -m benchmarks.run --ports 11436 11440 --cases 8 --output benchmark-local.json
~~~

The dashboard reads the committed report bundled with the package. Choose --routing-only and omit --ports for an offline deterministic comparison. Treat general answers marked answer_correctness_unverified as heuristic results.

## Neural retrieval

Run a separate llama.cpp server with Nomic Embed Text v1.5 and set NEUROROUTE_EMBED_PORT=11437 before starting NeuroRoute.

~~~sh
llama-server -m nomic-embed-text-v1.5.Q4_K_M.gguf --host 127.0.0.1 --port 11437 --embedding --pooling mean -ngl 0
python -m benchmarks.retrieval --port 11437 --output retrieval-local.json
~~~

The graph can use lexical or neural retrieval. Try Docs: which service caters to conversational traffic? and inspect the graph revisions. Once generated, the first request caches corpus vectors by source and text. Replacing a document invalidates its previous vectors. The quantized weights are available from [Nomic](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF).

## Media recognition

Set NEUROROUTE_OCR_COMMAND to a local Tesseract executable with English language data. To transcribe audio, start a [whisper.cpp server](https://github.com/ggml-org/whisper.cpp/tree/master/examples/server) with English weights and set NEUROROUTE_WHISPER_PORT=11438.

~~~sh
whisper-server -m ggml-tiny.en.bin --host 127.0.0.1 --port 11438
python -m uvicorn neuroroute.api:app
~~~

Choose Image and upload a PNG, or choose Audio and upload a short 16-bit mono WAV sampled at 16 kHz. The dashboard returns recognized text with the graph and verification status. Use python -m benchmarks.media_smoke to assert a known phrase from a fixture.

For the CPU audio smoke test, take four seconds from the [whisper.cpp JFK fixture](https://github.com/ggml-org/whisper.cpp/blob/master/samples/jfk.wav). The short-clip decoder settings below are the ones measured in the smoke test.

~~~sh
ffmpeg -ss 4 -t 4 -i jfk.wav -ac 1 -ar 16000 -c:a pcm_s16le jfk-short.wav
whisper-server -m ggml-tiny.en.bin --host 127.0.0.1 --port 11438 -t 3 -ng -ac 576 -bs 1 -bo 1 -nf
python -m benchmarks.media_smoke audio jfk-short.wav "what your country can do"
~~~

## Visual questions

Use a llama.cpp vision-capable model and projector. Set NEUROROUTE_VISION_PORT=11439 before starting the API. Choose Visual question in the dashboard, upload a PNG and ask an image question. The API records the vision model call and token usage. The confidence field remains heuristic.

~~~sh
llama-server -m SmolVLM-256M-Instruct-Q8_0.gguf --mmproj mmproj-SmolVLM-256M-Instruct-Q8_0.gguf --host 127.0.0.1 --port 11439 -ngl 0 --no-mmproj-offload -c 2048
python -m benchmarks.vision_smoke
~~~

The smoke command generates two solid-color PNGs and checks both model responses. [SmolVLM weights and projector](https://huggingface.co/ggml-org/SmolVLM-256M-Instruct-GGUF/tree/main)

## Demonstrate a failed verification

Run pytest tests/test_completion.py -k invents_a_quote. The fixture uses the real corpus and injects a model answer that states the opposite of the retrieved text while keeping its source ID. The trace records citation_quote_mismatch, then a revised graph supplies the matching source extract.

## Independent semantic verification

Install the CPU extra with python -m pip install -e ".[nli]". Download config.json, tokenizer.json and onnx/model_quint8_avx2.onnx from the pinned model revision. Save the ONNX file alongside the other two files. Set NEUROROUTE_NLI_DIR to that directory and configure a local text generator. A quality-profile document query can select the semantic-verifier node if its generation and verification both fit the budget. Set NEUROROUTE_CALIBRATION_FILE to a measured bundle if you want its scoped annotations.

~~~sh
python -m benchmarks.semantic --model-dir path/to/model --output semantic-local.json
python -m benchmarks.semantic --model-dir path/to/model --anli-zip anli_v1.0.zip --output semantic-anli-local.json
~~~

[MiniLM model files](https://huggingface.co/cross-encoder/nli-MiniLM2-L6-H768/tree/c847a3c) · [ANLI dataset](https://github.com/facebookresearch/anli)

## Live model recovery

Start the two SmolLM2 llama.cpp servers from the [text model setup](#text-model-setup), using ports 11435 and 11436 in that order. Use llama.cpp b12835 and the matching quantized instruct weights. Run the dashboard with the two text providers configured and the optional NLI, neural retrieval and Ollama providers disabled for this rehearsal.

```powershell
$env:NEUROROUTE_LLAMA_PORTS = "11435,11436"
python -m uvicorn neuroroute.api:app --host 127.0.0.1 --port 8765
```

Open the [local dashboard](http://127.0.0.1:8765/). Under **What happens when an answer fails?**, open **Run your own comparison**, select **Load a live example**, then **Compare retries off and on**. Point to the initial `model-1-grounded` graph and the quote mismatch in each arm. The left arm releases no answer because its revision budget is zero. The right arm changes to `extract-evidence`, reuses the retrieval node, and returns `[routing#1] The NeuroRoute handbook states that Relay handles interactive requests.`. The revised attempt uses zero model calls. The preset is a selected stress prompt aimed at the cited-evidence path. Results can vary with different weights or provider settings.

To reproduce the recorded rehearsal and the separate paired benchmark through the API:

```powershell
python -m benchmarks.live_recovery --ports 11435 11436 --demo --output live-demo-local.json
python -m benchmarks.live_recovery --ports 11435 11436 --repeats 3 --output live-recovery-local.json
```
