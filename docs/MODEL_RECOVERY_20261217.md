# Ollama model recovery — 2026-12-17

Read-only inventory of the tags in `lost.txt` plus the renderer/parser restores named in the brief (Gaston ×2, Tongyi ×2, Nex ×3, OmniCoder ×3). No `ollama pull`, `ollama create`, or `ollama rm` was run. Nothing was written to the Ollama store. Identity is a sha256 match. A same-family file is a different sha with the same `general.name`, architecture, and `general.file_type`.

`refresh_from_backends` (`portal/platform/inference/cli/model_refresh.py:353`) plans every Ollama id from `config/backends.yaml`: a library tag is pulled, a full `repo`/`filename`/`sha256` pin is downloaded and created, a `-ctxNk` tag is derived from its base, and a `portal5/` tag or an unpinned local import is skipped (`model_refresh.py:100-119`, `:459`). `hf_resolve_url` always requests `resolve/main` (`model_refresh.py:94-97`), so a pin cannot fetch the older Qwen revision below. `portal models import-gguf` (`models.py:180`) writes `temperature 0.7` and `num_ctx 8192` and is the wrong restore path. `portal models apply-renderers` lives in `renderers.py:297`, not `models.py`. `prune-orphans` walks both `manifests/` and `manifests-v2/` (`models.py:638-643`); this note does not re-prove the scan that deleted the blobs.

Current tags were read with `POST /api/show` and the manifests under `/Volumes/data01/ollama/models/manifests-v2/` on 2026-12-17. GGUF key/values are the `metadata/sha256-*.json` files that survived the blob delete. Publisher bytes were read from the Hugging Face tree API and from `https://registry.ollama.ai/v2/<repo>/manifests/<tag>`.

## Classes

- **RECOVERABLE-IDENTICAL** — the original file's sha256 is published or already the installed blob.
- **RECOVERABLE-SAME-FAMILY** — a different sha of the same model is what can be fetched. Differences are in the notes.
- **Not closed** — the original sha was not found on the avenues that could be read. The NAS (`10.0.0.76`, `/volume1/NetBackup`) refused SSH (`Permission denied (publickey,password)`), so it was not searched. That is not a claim the file is gone.

`general.file_type` 15 is the value Ollama reports as quantization level `Q4_K_M` on these tags. `file_type` 2 is `Q4_0` on the gemma4 QAT tags.

## Tags that are already the published file

Language-model blob equals the publisher's current file. Recovery is verify, not download, except where a row says a layer is missing.

| Tag | Original = current sha256 | Publisher file | Also true |
|---|---|---|---|
| `bespoke-minicheck:latest` | `78b0a71988a541f68f360986abbc7e8213e734b85f3553225993e0391a56dbef` | registry `library/bespoke-minicheck:latest`, 4,712,802,816 bytes | internlm2, file_type 15, stop `<\|eot_id\|>`, temperature 0. No renderer. |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k`, `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` | `2f5a5f480849032256ba35170f4e24d869bdd5eb7c989f6370b25883b57b3eb9` | registry `…/Q4`, 22,067,041,184 bytes | qwen35moe, file_type 15, renderer/parser `qwen3.5`. num_ctx 24576 and 8192. |
| `gemma4:12b-it-qat-ctx16k` | `faff1a63667fac17ac5e777f47114688fcefea96e220e211aaa8d62c2c4561f1` | registry `gemma4:12b-it-qat`, 6,975,877,728 bytes | file_type 2. Projector `e70b0e5cd80323d5d588b4ed06780356b7b1ba03995a4b8164c6ae9db0ff5989` is on disk (175,115,264) and in the registry manifest. renderer/parser `gemma4`, num_ctx 16384. |
| `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` | `7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df` | registry `gemma4:26b-a4b-it-q4_K_M`, 17,987,569,344 bytes | file_type 15, renderer/parser `gemma4`, num_ctx 131072, temperature 0. |
| `gemma4:26b-a4b-it-qat-ctx128k`, `gemma4:26b-a4b-it-qat-ctx64k`, `gemma4:26b-a4b-it-qat-ctx32k`, `gemma4:26b-a4b-it-qat-ctx16k`, `gemma4:26b-a4b-it-qat-ctx8k-hunt` | `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | registry `gemma4:26b-a4b-it-qat`, 14,439,361,440 bytes | file_type 2. Projector `d8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239` is on disk (1,194,827,744) and in the registry manifest. renderer/parser `gemma4`. |
| `gemma4:31b-it-qat-ctx16k` | `0374ce7b0124db9ba96fc649e835c531223ee224a497ce88a374baaea10932ec` | registry `gemma4:31b-it-qat`, 17,650,999,456 bytes | Projector `8e239c9c592541c9f537fff75677ea30d8af1e14ba63d27cf245423b7d0a688b` (1,200,726,016) is in the registry manifest and **absent** locally. Metadata name `31B_dequant_it_hf_new`. |
| `gemma4:e4b-it-qat-ctx16k` | base `e8b6a059ba86947a44ace84d6e5679795bc41862c25c30513142588f0e9dba1d` | registry `gemma4:e4b-it-qat`, 5,154,939,136 bytes | **Tag is not installed.** Base and `-ctx8k` are. Projector `c6398448d84a4836fdedf58f9775979e69ae0cc4dfdf4d697b5597693a555b12` is on disk. |
| `glm-4.7-flash:Q4_K_M-ctx24k`, `glm-4.7-flash:Q4_K_M-ctx24k-agentic`, `glm-4.7-flash:Q4_K_M-ctx64k-agentic` | `9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950` | registry `glm-4.7-flash:Q4_K_M`, 19,019,269,280 bytes | renderer/parser `glm-4.7`. Agentic twins add min_p 0.01, temperature 1, top_p 0.95, repeat_penalty 1. |
| `glm-4.7-flash:Q4_K_M-ctx32k-agentic` | same sha | same | **Tag is not installed.** |
| `granite4.1:30b-ctx96k` | `b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6` | registry `granite4.1:30b`, 17,490,240,736 bytes | num_ctx 98304. No renderer. |
| `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k` | `467d639d9338124fe61c0aa6f31ad2cd240627a4e7a8f9e8d5d19e58278f01d1` | HF `K2-Horizon-MoVA-36B-A4B-Q4_K_M.gguf`, 22,701,885,664 bytes | num_ctx 65536. No renderer line in `/api/show`. |
| `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` | `b520a8992e94c4d61e6a0833edffc499a46f42522df446c290d75dc5787a9158` | HF `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-Q4_K_M.gguf`, 25,477,403,616 bytes | renderer/parser `nemotron-3-nano`, num_ctx 32768. |
| `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` | `fae235858850268b6122aab0430e7fb727be14a85e125df27e630ccf410a9796` | HF `THUDM_GLM-Z1-32B-0414-Q4_K_M.gguf`, 19,680,022,656 bytes | num_ctx 32768. No renderer. |
| `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` | `ff25291b2599fb927a835e624d2b3540106af61761c3fa57ac4264046dbec002` | HF `ornith-1.0-35b-Q4_K_M.gguf`, 21,166,757,760 bytes | renderer/parser `qwen3.5`, num_ctx 65536. |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf`, `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k` | `b1fc8ee10f916da019dbb1d177854fa3b6421fbea1e93839a2061861308e1de7` | HF `gemma-4-31b-jang-crack-Q4_K_M.gguf`, 18,687,057,344 bytes | renderer/parser `gemma4`, stop `<turn\|>`. ctx8k adds num_ctx 8192. |
| `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` | `cd21e8dbb0f3b66156c864e2c33b4edc390070a142e6fab82bc0f61fa157c5f4` | HF `foundation-sec-8b-reasoning-q8_0.gguf`, 8,540,948,640 bytes | num_ctx 8192. The backends entry is still unpinned (`restore_backends.log` skipped it). |
| `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M` | `261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54` | HF `gemma-4-E4B-it-OBLITERATED.Q4_K_M.gguf`, 5,302,272,672 bytes | renderer/parser `gemma4`. Stops include `<turn\|>`. The ctx2k derive is not in `lost.txt`; `restore_backends.log` failed it on that stop. |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M`, `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k`, `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` | `fbaa4eb3e2365abffd495c5efa7df88c2b2a5088ba32cd2895973d130991e92b` | HF `Huihui-Qwen3.6-35B-A3B-abliterated.Q4_K_M.gguf`, 21,166,758,784 bytes | renderer/parser `qwen3.5`. mmproj below. |
| `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k` | `22ef4df3a60aa194d85b88808d54b258631aa920d9926a89a3fb353190143817` | HF `VulnLLM-R-7B.Q4_K_M.gguf`, 4,683,074,464 bytes | num_ctx 32768. |
| `hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M` | `81b64d05a23b17b34c475f42b3e72fbde62d4b92cc34541f7a8031d0752deafa` | HF `MiniCPM5-1B-Q4_K_M.gguf`, 688,065,920 bytes | stops `<s>`, `<\|im_start\|>`, `<\|im_end\|>`. |
| `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k` | `63c2ecc461ca545134b670c660e76fa20f47240f8d39b6510bfd21c4dd6e072f` | HF `flint-UD-Q4_K_XL.gguf`, 25,054,688,704 bytes | renderer/parser `flint`, num_ctx 262144. |
| `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` | `a235d23638cc5549cb1ff61da7522c8a7e97f056f27093462a1e56f35aba91d8` | HF `LFM2.5-24B-A2B-UD-Q4_K_XL.gguf`, 14,876,901,632 bytes | num_ctx 98304. `renderers.yaml` allow-list keeps this pair on the raw template. |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k`, `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k`, `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` | `707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450` | HF `Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf`, 22,360,456,160 bytes | mmproj below. |
| `huihui_ai/qwen3.5-abliterated:9b`, `huihui_ai/qwen3.5-abliterated:9b-ctx64k`, `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | `afb54ad43a39f947407f5cabc59856348d70e072baa5c62d436332157c151bcd` | registry `huihui_ai/qwen3.5-abliterated:9b`, 6,594,462,816 bytes | Legacy `manifests/` base matches this sha. |
| `huihui_ai/Qwen3.6-abliterated:27b`, `huihui_ai/Qwen3.6-abliterated:27b-ctx32k` | `9ea43be17d50a027501aa6adb51086291f1911eebca7e3761974440349b4c168` | registry `huihui_ai/Qwen3.6-abliterated:27b`, 17,420,420,832 bytes | Legacy base matches. |
| `lfm2.5:8b-ctx16k` | `63c9be0cc3d5d7b0377161064a74c82b1a5a6ee9ba4a9a3cf034293d6dd09282` | registry `lfm2.5:8b`, 5,156,064,416 bytes | renderer/parser `lfm2` / `lfm2-thinking`, num_ctx 16384, temperature 0.2. Legacy base matches. |
| `mistral-small3.2:24b-ctx16k` | `41a5b0c36a28a3a0480ce2e4007d3a21e3298be70e2b9a103960581412997dca` | registry `mistral-small3.2:24b`, 15,177,369,888 bytes | num_ctx 16384, temperature 0.15. |
| `qwen3-vl:32b-ctx16k` | `6e416d39200aae1cec3ea197c5a5ebbaf214ccddc9561bcc0ec7157c83b2a99b` | registry `qwen3-vl:32b`, 20,910,274,496 bytes | renderer/parser `qwen3-vl-thinking`, num_ctx 16384. |
| `qwen4:35b-a3b-q4_K_M-ctx128k` | `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` | registry `qwen4:35b-a3b-q4_K_M`, 36,078,191,648 bytes | Second layer `fa3362663e3f003bf4b5af85b263beab3f9ca2deb1375b4237445cba3e159b2e` (metadata: Qwen4 35B A3B, type clip). renderer/parser `qwen4`, num_ctx 131072. |
| `portal5/spark-x2.6:q4_K_M-ctx64k` | `91cb2811aebb47ac916aa619d27d4cdd7f4143106b7917accb8ead4cd7f5cbd9` | HF `XHToken/Spark-X2.6-4B-GGUF` `Spark-X2.6-4B-Q4_K_M.gguf`, 3,543,441,312 bytes | spark2_5, file_type 15, name `Dense F32`. num_ctx 65536. No renderer. |
| `portal5/ornith15ab-35b:q4_K_M-ctx256k` | `aa00affdd836901cfeca375b5ecd5f691f70042d3ba8dec7f669dc08aeaacdd3` | HF `ressl/Ornith-1.5-35B-A3B-uncensored-GGUF` `Ornith-1.5-35B-A3B-uncensored-Q4_K_M.gguf`, 21,713,462,656 bytes | Same model and projector on the installed base tag `hf.co/ressl/Ornith-1.5-35B-A3B-uncensored-GGUF:Q4_K_M` (`/api/show` FROM those two blobs, renderer/parser `qwen3.5`). The portal5 tag adds renderer/parser `ornith`, num_ctx 262144, stop `<\|im_end\|>`. Projector `e336e2a1d4bc7c1eddb426f4b5d461a2f1cf412d5f7818119db949d9238ea418` is on disk. |
| `orcacyber-nano-1.0:ctx64k` | `4214beb4c3ee2323d97d19a5c6a3327f25d969c7db26956e2fc917cf297dc289` | already restored from thebrain (`restore2.sh` scp). Blob is still on `thebrain:/usr/share/ollama/.ollama/models/blobs/`. Draft `f854eb8f1e4fdd133a7375b9aa78792548e561f6d8b95da7660e91db56f85382` is the second FROM. | renderer/parser `qwen3.8` / `qwen3.5`. |

Verify any row with the blob path `/Volumes/data01/ollama/models/blobs/sha256-<sha>` and `shasum -a 256`. The sha above is the expected digest.

### Missing derives (same blob, tag absent)

`gemma4:e4b-it-qat-ctx16k`, weights identical to the installed base:

```
printf 'FROM gemma4:e4b-it-qat\nPARAMETER num_ctx 16384\n' > /tmp/e4b-ctx16k.Modelfile
ollama create gemma4:e4b-it-qat-ctx16k -f /tmp/e4b-ctx16k.Modelfile
ollama show gemma4:e4b-it-qat-ctx16k --modelfile
```

Expect `FROM` to contain `sha256-e8b6a059ba86947a44ace84d6e5679795bc41862c25c30513142588f0e9dba1d` and `PARAMETER num_ctx 16384`.

`glm-4.7-flash:Q4_K_M-ctx32k-agentic`, same recipe as the installed agentic twins:

```
printf 'FROM glm-4.7-flash:Q4_K_M\nRENDERER glm-4.7\nPARSER glm-4.7\nPARAMETER num_ctx 32768\nPARAMETER temperature 1\nPARAMETER top_p 0.95\nPARAMETER min_p 0.01\nPARAMETER repeat_penalty 1\n' > /tmp/glm-ctx32k-agentic.Modelfile
ollama create glm-4.7-flash:Q4_K_M-ctx32k-agentic -f /tmp/glm-ctx32k-agentic.Modelfile
```

Expect model blob `sha256-9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950`.

`gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k` was the reading-seat derive at `d67c7569e` (`config/modelfiles/gemma4-26b-a4b-it-q4_K_M-t0p3-ctx128k.Modelfile`: `FROM gemma4:26b-a4b-it-q4_K_M-ctx128k` and `PARAMETER temperature 0.3`). That file is not in HEAD; `e3cd1d1ec` replaced the seat with the t0p0 tag, which is installed. The weights match the registry. Recreate only the missing tag:

```
printf 'FROM gemma4:26b-a4b-it-q4_K_M-ctx128k\nPARAMETER temperature 0.3\n' > /tmp/gemma-t0p3.Modelfile
ollama create gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k -f /tmp/gemma-t0p3.Modelfile
```

Expect blob `sha256-7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df`.

`gemma4:31b-it-qat` projector (the ctx16k tag's second layer) is the registry layer and is not on disk:

```
ollama pull gemma4:31b-it-qat
test -f /Volumes/data01/ollama/models/blobs/sha256-8e239c9c592541c9f537fff75677ea30d8af1e14ba63d27cf245423b7d0a688b
shasum -a 256 /Volumes/data01/ollama/models/blobs/sha256-8e239c9c592541c9f537fff75677ea30d8af1e14ba63d27cf245423b7d0a688b
```

Expect `8e239c9c592541c9f537fff75677ea30d8af1e14ba63d27cf245423b7d0a688b` and 1,200,726,016 bytes. A pull that changes the language blob `0374ce7b0124db9ba96fc649e835c531223ee224a497ce88a374baaea10932ec` has moved the registry and should be stopped.

## Qwen3.8-27B — original file is still published

Lost tags `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M`, `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k`, `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k`, and `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` are not installed (`/api/show` 404). HEAD renamed the seats to `UD-Q4_K_M` in `9fc2a0762`.

| | Original | Seated now |
|---|---|---|
| Tag | `…:Q4_K_M` and the three `-ctxNk` derives | `…:UD-Q4_K_M`, `-ctx32k` (32768), `-ctx96k` (98304). No ctx128k. |
| File | `unsloth/Qwen3.8-27B-GGUF` `Qwen3.8-27B-UD-Q4_K_M.gguf` at revision `4ca720788d1e01f1bff70c033e0d0028fd02e502` (2026-08-20, "Upload imatrix") | same filename on `main` |
| sha256 | `322e194ff79741c7baa497c240f677f54b201b0efab44ca8e50f122b39123482` | `1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529` |
| bytes | 16,464,440,224 | 16,564,259,744 |
| Metadata | qwen35, file_type 15, 65 blocks, ctx 262144, imatrix entries **496**, captured by Ollama 0.40.0 | same architecture and block count, imatrix entries **497**, captured by Ollama 0.40.23 |

The lost tag was named `Q4_K_M`. The file at that sha is the UD-Q4_K_M quant, not a separate non-UD `Q4_K_M` file. Tree `4ca720788d` has no plain `Qwen3.8-27B-Q4_K_M.gguf`; it has `Q4_0`, `Q4_1`, `Q8_0`, and the UD set. Class for the four lost tags: **RECOVERABLE-IDENTICAL**. The bytes are not on the local blobs, `hf-cache`, `~/.cache/huggingface`, or `thebrain:/usr/share/ollama/.ollama/models/blobs` (jarvis's store is empty). They are on Hugging Face.

The seated UD tags are a different artifact (99,819,520 bytes larger, one more imatrix entry). They also reference mmproj `83ee4f4f205fa514161778c41df1ea14144faa0f713510893b63c2395f5c2d53`, which is **absent** locally and is HF `mmproj-BF16.gguf` (931,146,432 bytes) at both revision `4ca720788d` and `main`. `/api/show` on the seated tags has renderer/parser `qwen3.5` and stops that include `<think>`. `forbidden_stops` (`model_refresh.py:200-206`) rejects `<think>`.

```
huggingface-cli download unsloth/Qwen3.8-27B-GGUF \
  Qwen3.8-27B-UD-Q4_K_M.gguf mmproj-BF16.gguf \
  --revision 4ca720788d1e01f1bff70c033e0d0028fd02e502 \
  --local-dir /tmp/qwen38-322e194f
shasum -a 256 /tmp/qwen38-322e194f/Qwen3.8-27B-UD-Q4_K_M.gguf /tmp/qwen38-322e194f/mmproj-BF16.gguf
```

Expect `322e194ff79741c7baa497c240f677f54b201b0efab44ca8e50f122b39123482` and `83ee4f4f205fa514161778c41df1ea14144faa0f713510893b63c2395f5c2d53`. Then, without replacing the seated UD tags, create the old names. Repeat `num_ctx` 32768, 98304, and 131072 for `-ctx32k`, `-ctx96k`, and `-ctx128k`. Leave `<think>` out of `PARAMETER stop` unless a separate decision overrides the guard.

```
cat > /tmp/qwen38-q4km.Modelfile << 'EOF'
FROM /tmp/qwen38-322e194f/Qwen3.8-27B-UD-Q4_K_M.gguf
EOF
ollama create hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M -f /tmp/qwen38-q4km.Modelfile
ollama show hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M --modelfile
```

`/api/show` model digest must be `sha256:322e194ff79741c7baa497c240f677f54b201b0efab44ca8e50f122b39123482`. Delete `/tmp/qwen38-322e194f` after the creates. Config stays on the UD seats until the orchestrator decides.

## KAT-Coder — original sha not found; bartowski Q4_K_M is a different file

Lost tags `kat-coder-v2.5-dev:Q4_K_M` and `kat-coder-v2.5-dev:Q4_K_M-ctx32k` are not installed. Metadata for the lost blob:

- sha256 `42cec5eb7c61079fbfb3a53803535354cafef9fb51415425eac9e12be4a547e3`
- `general.name` `KAT Coder V2.5 Dev`, architecture `qwen35moe`, file_type 15, size label `256x2.6B`, 40 blocks, ctx 262144
- imatrix chunks 802, entries 510, dataset `/training_dir/calibration_datav5.txt`, file `/models_out/KAT-Coder-V2.5-Dev-GGUF/Kwaipilot_KAT-Coder-V2.5-Dev-imatrix.gguf`
- captured by Ollama 0.34.2
- not in git as a backends pin (`42cec5eb` appears in fleet-closeout notes, not as a `sha256:` pin)

Seated replacement (`9fc2a0762`): `hf.co/bartowski/Kwaipilot_KAT-Coder-V2.5-Dev-GGUF:Q4_K_M` and `-ctx32k`.

- sha256 `4221c26e5663502d1c96fc901c9967d0e70ce2dcfaa5a9fb9280a46bd19e3c07`, 21,391,448,480 bytes
- HF file `Kwaipilot_KAT-Coder-V2.5-Dev-Q4_K_M.gguf`
- that oid is already the file at the first folder commit `d44987501d49` (2026-07-23). It was not a later replacement of `42cec5eb`.
- same name, architecture, file_type, block count, and imatrix path as the lost metadata
- renderer/parser `qwen3.5`; ctx32k is num_ctx 32768
- blob is on disk

Other Q4_K_M publishes checked, none is `42cec5eb`:

| Repo | Q4_K_M oid | bytes |
|---|---|---|
| `mradermacher/KAT-Coder-V2.5-Dev-GGUF` | `c9217cfff9da7bc7…` | 21,166,758,464 |
| `mradermacher/KAT-Coder-V2.5-Dev-i1-GGUF` | `36b86b60f2eb38e6…` | 21,166,758,720 |
| `sxlmnwb/KAT-Coder-V2.5-Dev-Q4_K_M-GGUF` | `65e080d1198cac29…` | 21,166,758,016 |

Not on local blobs, hf-cache, or thebrain. Class: **RECOVERABLE-SAME-FAMILY**. The identical sha was not found. NAS was not readable.

No download is required to keep the seated bartowski tags. To look further, search the NAS for `sha256-42cec5eb7c61079fbfb3a53803535354cafef9fb51415425eac9e12be4a547e3`. Do not treat `4221c26e…` as the screened local import (`config/portal.yaml` fast-repair comment at the 2026-12-17 re-seat).

## AgentWorld — published XL matches what is seated, not the lost sha

`portal5/agentworld-35b:ud-q4_K_XL-ctx256k` is installed.

- Lost metadata sha `8ba0b6bf26d214f1fa82da7b7a13c204ca2419c76f7b7a7406fccdfb8d0559f5`: name `Qwen-Agentworld-35B-A3B`, qwen35moe, file_type 15, quantized_by Unsloth, imatrix chunks 76 / entries 510, file `Qwen-AgentWorld-35B-A3B-GGUF/imatrix_unsloth.gguf`, 40 blocks, ctx 262144. Blob absent. Not on thebrain.
- Seated sha `106ebe66149eb4747b7f09022f6892c19ee251012183f8dcc45e983ced695a71`, 22,324,804,864 bytes, same metadata fields (same imatrix counts).
- HF `unsloth/Qwen-AgentWorld-35B-A3B-GGUF` `Qwen-AgentWorld-35B-A3B-UD-Q4_K_XL.gguf` is `106ebe66149e…` on `main` and on early commit `643551abe697`. The tree does not contain `8ba0b6bf`. UD-Q4_K_M on that repo is `e7a8eafdd8013443…` (22,134,529,280), also not `8ba0b6bf`.

Class: **RECOVERABLE-SAME-FAMILY**. The seated file is the published UD-Q4_K_XL and is already on disk (renderer/parser `qwen3.5`, num_ctx 262144). The lost sha was not found on the avenues that could be read. The manifest has no projector layer.

## OmniCoder — today's tags match the published sha

`config/portal.yaml:3701-3703` is the import record: `hf_id: mradermacher/OmniCoder-2-9B-GGUF`, `filename: OmniCoder-2-9B.Q4_K_M.gguf`, `ollama_name: omnicoder2:9b-q4_k_m`. There is no sha pin on that entry. The restore Modelfile was `FROM hf.co/mradermacher/OmniCoder-2-9B-GGUF:Q4_K_M`, then `FROM omnicoder2:9b-q4_k_m` plus `num_ctx` 8192 and 262144.

| Layer | sha256 | HF file | bytes | on disk |
|---|---|---|---|---|
| model | `4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d` | `OmniCoder-2-9B.Q4_K_M.gguf` | 5,629,109,504 | yes |
| mmproj | `b15ee0d94972dcdc5bebac9ad140ffbf703aa2f2e54e283b241130f60eff031c` | `OmniCoder-2-9B.mmproj-Q8_0.gguf` | 624,229,760 | yes |

Metadata: name `OmniCoder 2 9B`, qwen35, file_type 15, `general.url` `https://huggingface.co/mradermacher/OmniCoder-2-9B-GGUF`, `mradermacher.quantized_at` `2026-03-25T10:49:29+01:00`, source `https://huggingface.co/Tesslate/OmniCoder-2-9B`. All three tags (`omnicoder2:9b-q4_k_m`, `omnicoder2:9b-q4_k_m-ctx8k`, `portal5/omnicoder2-9b:q4_K_M-ctx256k`) use both blobs. Class: **RECOVERABLE-IDENTICAL**, already present.

Renderer/parser are empty. `renderers.yaml` maps architecture `qwen35` to `qwen3.5` / `qwen3.5`. The weights match; the chat repair does not. Re-apply only if a probe is wanted:

```
printf 'FROM omnicoder2:9b-q4_k_m\nRENDERER qwen3.5\nPARSER qwen3.5\n' > /tmp/omni-renderer.Modelfile
ollama create omnicoder2:9b-q4_k_m -f /tmp/omni-renderer.Modelfile
```

Repeat with `PARAMETER num_ctx 8192` and `262144` for the two derives. After create, both FROM digests must be unchanged.

## Nex — weights match; BF16 mmproj is not on disk

`hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M`, `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k`, and `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` share model sha `ae3f4e85e1558c2480eb1ae1458b9eace7d9bdd9cb79393f0490a0cf446c94fa` (22,114,211,808 bytes), which is HF `sjakek/Nex-N2-mini-GGUF` `Nex-N2-mini-UD-Q4_K_M.gguf`. Metadata: name `Nex N2 Mini`, qwen35moe, file_type 15, ctx 262144. renderer/parser `qwen3.5` is present on `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M`, on `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k` (num_ctx 16384), and on `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` (num_ctx 32768). Commit `909fc05bd` records that ctx32k had been rebuilt from the bare blob without the parent renderer and was created again from the parent.

The manifest does not include a projector. Lost metadata sha `dec669fa3d106affe37fda4a4771270a79c39ed5fda8985ee0d9865e7f46c181` is HF `mmproj-BF16.gguf` (902,821,856 bytes, type clip). The blob is not local and not on thebrain. Class for the language weights: **RECOVERABLE-IDENTICAL**, already present. The mmproj is **RECOVERABLE-IDENTICAL** and not attached:

```
huggingface-cli download sjakek/Nex-N2-mini-GGUF mmproj-BF16.gguf --local-dir /tmp/nex-mmproj
shasum -a 256 /tmp/nex-mmproj/mmproj-BF16.gguf
```

Expect `dec669fa3d106affe37fda4a4771270a79c39ed5fda8985ee0d9865e7f46c181`. Attaching it is a separate `FROM` line on a new create; the current tags do not have that layer.

## Gaston LFM2.5 ×2 — weights match; renderer is empty

`hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M` and `-ctx8k`.

- sha `8c566f1d45e370f82ffa59d7ed563df955680b810b517c94fe6c1fbdab3ee29a`, 5,155,564,704 bytes
- HF `LFM2.5-8B-A1B-Uncensored-Gaston-Q4_K_M.gguf` (same oid and size)
- metadata name `LFM2.5-8B-A1B-Uncensored-Gaston`, lfm2moe, file_type 15, version v4, ctx 128000
- `/api/show`: no RENDERER, no PARSER. ctx8k is only `PARAMETER num_ctx 8192`
- `renderers.yaml:20` records that on 2026-10-30 this ctx8k tag carried `lfm2` / `lfm2-thinking`

Class: **RECOVERABLE-IDENTICAL** for the weights, already present. The renderer pair recorded on 2026-10-30 is not on the tag. `renderers.yaml:65-68` says the `lfm2` / `lfm2-thinking` pair failed the probe on the 24B LFM2.5 and was restored to the raw template; that note does not name the Gaston tags. Re-apply only with a probe:

```
printf 'FROM hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M\nRENDERER lfm2\nPARSER lfm2-thinking\nPARAMETER num_ctx 8192\n' > /tmp/gaston-ctx8k.Modelfile
ollama create hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k -f /tmp/gaston-ctx8k.Modelfile
```

The model digest must stay `sha256:8c566f1d45e370f82ffa59d7ed563df955680b810b517c94fe6c1fbdab3ee29a`.

## Tongyi ×2 — weights match the library tag; renderer is empty

`huihui_ai/tongyi-deepresearch-abliterated:latest` and `huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k`. (`:latest-ctx32k` is not installed; it is not in `lost.txt`.)

- sha `d8dedb5ffdb6ec5a363415148f002b6570c4eb082556d970fc717710e99c74bb`, 18,556,686,368 bytes
- equals registry `huihui_ai/tongyi-deepresearch-abliterated:latest`
- metadata: `Huihui Tongyi DeepResearch 30B A3B Abliterated`, qwen3moe, file_type 15, ctx 131072
- `/api/show` stops `<\|im_start\|>` and `<\|im_end\|>`, no RENDERER/PARSER. ctx64k adds num_ctx 65536
- `renderers.yaml:34-37` maps `qwen3moe` to `qwen3-coder` / `qwen3-coder`

Class: **RECOVERABLE-IDENTICAL** for the weights, already present. Renderer is not the table pair. Same create pattern as Gaston, `FROM` the installed tag, `RENDERER qwen3-coder`, `PARSER qwen3-coder`, and `PARAMETER num_ctx 65536` on the ctx64k tag. Digest must stay `d8dedb5f…`.

## Inkling — installed pack is not the GGUF the registry returned

`inkling-2-mini:ctx256k` is installed. `restore_backends.log` records `ollama pull inkling-2-mini:latest` failing: the manifest required Ollama v0.40.22 or newer (client was v0.40.21). Homebrew `ollama` is now 0.40.23. The running server is `/Users/chris/ollama-current/ollama`.

Local `manifests-v2/.../inkling-2-mini/latest` is a manifest list (llamacpp + mlx). `ctx256k` has 1,277 tensor layers, 19,542,988,102 tensor bytes, `model_format` `safetensors`, renderer/parser `inkling2`, `requires` 0.40.22. There is no single weight sha. `FROM` in `/api/show` is `inkling-2-mini:ctx256k`.

`GET https://registry.ollama.ai/v2/library/inkling-2-mini/manifests/latest` with the docker manifest Accept header returns one GGUF layer `sha256:cbdf3fa9dc50a4124977980f37da4f1fa764b0cfe800d275cd43d26ce2a81af4`, 17,627,940,768 bytes. That blob is not on disk. `…/manifests/ctx256k` is HTTP 404. The same GGUF manifest came back for the manifest-list and OCI-index Accept headers, so this client did not receive the safetensors pack the disk has.

No pre-deletion GGUF sha is in the orphan metadata. Class: **RECOVERABLE-SAME-FAMILY**. The registry GGUF and the installed safetensors pack are different artifacts. Pulling `inkling-2-mini:latest` may replace the installed pack; that decision belongs to the orchestrator. `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` (not in `lost.txt`) is a separate blob `0a8784aa059d6dba83ff99780371180b5376f2056af893c521b37792c64ffa02`, which is also on thebrain, with renderer/parser `inkling2` and num_ctx 32768.

## Projectors whose language weights already match

| Lost metadata sha | What it is | Where the file is | Attached to the current tag |
|---|---|---|---|
| `356dfaa3111376a4f7165e32e8749713378d1700b37cf52e0c50d9f23322334d` | Qwen3.6-35B-A3B mmproj, 902,822,624 bytes | HF `unsloth/Qwen3.6-35B-A3B-GGUF` `mmproj-BF16.gguf` (same oid and size). Also `thebrain:/usr/share/ollama/.ollama/models/blobs/sha256-356dfaa3…` (stat size 902,822,624) | No. Language blob `707a55a8…` matches HF. |
| `f4715b32106ad7b34f79b0da96f9a01a62d6c8e2d5d710ef61c5f0b2017bd95a` | Huihui Qwen3.6 mmproj Q8_0, 614,194,720 bytes | HF `mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF` `Huihui-Qwen3.6-35B-A3B-abliterated.mmproj-Q8_0.gguf` | No. Not on thebrain. |
| `dec669fa3d106affe37fda4a4771270a79c39ed5fda8985ee0d9865e7f46c181` | Nex mmproj BF16 | HF, see Nex | No. |
| `83ee4f4f205fa514161778c41df1ea14144faa0f713510893b63c2395f5c2d53` | Qwen3.8 mmproj BF16 | HF, see Qwen | Referenced by the seated UD tags, blob absent. |
| `8e239c9c592541c9f537fff75677ea30d8af1e14ba63d27cf245423b7d0a688b` | gemma4 31B QAT projector | registry `gemma4:31b-it-qat` | Referenced, blob absent. |
| `b15ee0d94972dcdc5bebac9ad140ffbf703aa2f2e54e283b241130f60eff031c` | OmniCoder mmproj Q8_0 | HF and local disk | Yes. |

Qwen3.6 mmproj, identical file, from the host that already has it:

```
scp thebrain:/usr/share/ollama/.ollama/models/blobs/sha256-356dfaa3111376a4f7165e32e8749713378d1700b37cf52e0c50d9f23322334d /tmp/qwen36-mmproj.gguf
shasum -a 256 /tmp/qwen36-mmproj.gguf
```

Expect `356dfaa3111376a4f7165e32e8749713378d1700b37cf52e0c50d9f23322334d`. HF `mmproj-F16.gguf` (`8971ee4f331ff0a4…`) and `mmproj-F32.gguf` are different files.

Huihui mmproj:

```
huggingface-cli download mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF \
  Huihui-Qwen3.6-35B-A3B-abliterated.mmproj-Q8_0.gguf --local-dir /tmp/huihui-mmproj
shasum -a 256 /tmp/huihui-mmproj/Huihui-Qwen3.6-35B-A3B-abliterated.mmproj-Q8_0.gguf
```

Expect `f4715b32106ad7b34f79b0da96f9a01a62d6c8e2d5d710ef61c5f0b2017bd95a`.

## HauhauCS portal tag

`portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k` is installed at `bbef58c37ce88820be9d98b6437f1cf4bac890c947bd55fc7b68e22098574231` with renderer/parser `qwen3.5` and num_ctx 262144. HF `HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive-GGUF` returned HTTP 401, so that repo was not compared. The fredrezones55 registry tag is a different sha (`2f5a5f48…`). Class for the portal5 tag: weights present; publisher sha **not confirmed** (401 and NAS unread). Do not call it identical.

## Avenues

| Avenue | Result |
|---|---|
| `/Volumes/data01/ollama/models/blobs` | Originals `322e194f`, `42cec5eb`, `8ba0b6bf`, `dec669fa`, `f4715b32`, `356dfaa3`, `83ee4f4f`, `8e239c9c` absent. The seated shas in the tables are present. |
| `metadata/sha256-*.json` | Key/values survived for those missing blobs. |
| `/Volumes/data01/hf-cache`, `~/.cache/huggingface`, `/Volumes/data01/hunt_staging` | No filename matching those original prefixes. |
| `thebrain` `/usr/share/ollama/.ollama/models/blobs` | Has `356dfaa3` (Qwen3.6 mmproj), `4214beb4` (OrcaCyber), `0a8784aa` (Inkling abliterated). Does not have `322e194f`, `42cec5eb`, `8ba0b6bf`, `dec669fa`, `f4715b32`. `/home/jarvis/.ollama/models/blobs` is empty. |
| NAS `10.0.0.76` | SSH publickey/password denied. Not searched. |
| Hugging Face and `registry.ollama.ai` | Cited per row above. Read 2026-12-17. |

## Per-tag result

`POST /api/show` on 2026-12-17. "Present" means that call returned the tag. Recovery commands are for the orchestrator. This lane did not run `ollama pull`, `ollama create`, or `ollama rm`.

Keep `refresh_from_backends` (`model_refresh.py:353`). Do not change it and do not edit `config/`. The backends comment that Qwen `322e194f` is gone is the claim this inventory replaces: that file is still `Qwen3.8-27B-UD-Q4_K_M.gguf` at Hugging Face revision `4ca720788d1e01f1bff70c033e0d0028fd02e502`. `hf_resolve_url` (`model_refresh.py:94-97`) always uses `resolve/main`, so a normal refresh cannot restore that revision. The orchestrator pins the revision. The seated `UD-Q4_K_M` tags stay until that decision.

| Tag | Original source / file / sha | Current state | Location found | Class | Recovery |
|---|---|---|---|---|---|
| `bespoke-minicheck:latest` | registry `library/bespoke-minicheck:latest` `78b0a71988a541f68f360986abbc7e8213e734b85f3553225993e0391a56dbef` | Present. | Registry matches the installed blob. | RECOVERABLE-IDENTICAL | None. `shasum -a 256` the blob. |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx24k` | registry `…:Q4` `2f5a5f480849032256ba35170f4e24d869bdd5eb7c989f6370b25883b57b3eb9` | Present. num_ctx 24576. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `fredrezones55/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4-ctx8k` | same sha | Present. num_ctx 8192. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:12b-it-qat-ctx16k` | registry `gemma4:12b-it-qat` `faff1a63667fac17ac5e777f47114688fcefea96e220e211aaa8d62c2c4561f1` | Present. Projector `e70b0e5c…` on disk. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-q4_K_M-t0p0-ctx128k` | registry `gemma4:26b-a4b-it-q4_K_M` `7121486771cbfe218851513210c40b35dbdee93ab1ef43fe36283c883980f0df` | Present. temperature 0, num_ctx 131072. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-q4_K_M-t0p3-ctx128k` | same parent sha; historical Modelfile temperature 0.3 at `d67c7569e` | `/api/show` 404. | Weights are the installed t0p0 parent. | RECOVERABLE-IDENTICAL | `printf` FROM the ctx128k parent plus `PARAMETER temperature 0.3`, then `ollama create` this tag. See Missing derives. |
| `gemma4:26b-a4b-it-qat-ctx128k` | registry `gemma4:26b-a4b-it-qat` `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5` | Present. | Registry. Projector `d8e2de16…` on disk. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-qat-ctx16k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-qat-ctx32k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-qat-ctx64k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:26b-a4b-it-qat-ctx8k-hunt` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `gemma4:31b-it-qat-ctx16k` | registry `gemma4:31b-it-qat` `0374ce7b0124db9ba96fc649e835c531223ee224a497ce88a374baaea10932ec` | Present. Projector `8e239c9c…` absent. | Language blob matches the registry. Projector is still in that manifest. | RECOVERABLE-IDENTICAL | `ollama pull gemma4:31b-it-qat`, then confirm projector sha and that `0374ce7b…` did not change. |
| `gemma4:e4b-it-qat-ctx16k` | registry `gemma4:e4b-it-qat` `e8b6a059ba86947a44ace84d6e5679795bc41862c25c30513142588f0e9dba1d` | `/api/show` 404. Base and `-ctx8k` are installed. Projector `c6398448…` on disk. | Registry. | RECOVERABLE-IDENTICAL | `ollama create` FROM `gemma4:e4b-it-qat` with `PARAMETER num_ctx 16384`. |
| `glm-4.7-flash:Q4_K_M-ctx24k` | registry `glm-4.7-flash:Q4_K_M` `9eba2761cf0b88b8bc11a065a7b5b47f1b13ce820e8e492cb1010b450f9ec950` | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `glm-4.7-flash:Q4_K_M-ctx24k-agentic` | same sha | Present. num_ctx 24576 plus the agentic parameters. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `glm-4.7-flash:Q4_K_M-ctx32k-agentic` | same sha | `/api/show` 404. | Weights are the installed base. | RECOVERABLE-IDENTICAL | `ollama create` FROM `glm-4.7-flash:Q4_K_M` with the agentic parameters and `num_ctx 32768`. |
| `glm-4.7-flash:Q4_K_M-ctx64k-agentic` | same sha | Present. num_ctx 65536. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `granite4.1:30b-ctx96k` | registry `granite4.1:30b` `b33e4376e3581d11236ea53ced6b38399f6e91c0a391488486dc0827972f23f6` | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/bartowski/K2-Horizon-MoVA-36B-A4B-GGUF:Q4_K_M-ctx64k` | HF `K2-Horizon-MoVA-36B-A4B-Q4_K_M.gguf` `467d639d9338124fe61c0aa6f31ad2cd240627a4e7a8f9e8d5d19e58278f01d1` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` | HF `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-Q4_K_M.gguf` `b520a8992e94c4d61e6a0833edffc499a46f42522df446c290d75dc5787a9158` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/bartowski/THUDM_GLM-Z1-32B-0414-GGUF:Q4_K_M-ctx32k` | HF `THUDM_GLM-Z1-32B-0414-Q4_K_M.gguf` `fae235858850268b6122aab0430e7fb727be14a85e125df27e630ccf410a9796` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/deepreinforce-ai/Ornith-1.0-35B-GGUF:Q4_K_M-ctx64k` | HF `ornith-1.0-35b-Q4_K_M.gguf` `ff25291b2599fb927a835e624d2b3540106af61761c3fa57ac4264046dbec002` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf` | HF `gemma-4-31b-jang-crack-Q4_K_M.gguf` `b1fc8ee10f916da019dbb1d177854fa3b6421fbea1e93839a2061861308e1de7` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/douyamv/Gemma-4-31B-JANG_4M-CRACK-GGUF:gemma-4-31b-jang-crack-Q4_K_M.gguf-ctx8k` | same sha | Present. num_ctx 8192. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/fdtn-ai/Foundation-Sec-8B-Reasoning-Q8_0-GGUF:Q8_0-ctx8k` | HF `foundation-sec-8b-reasoning-q8_0.gguf` `cd21e8dbb0f3b66156c864e2c33b4edc390070a142e6fab82bc0f61fa157c5f4` | Present. Backends pin still unpinned. | HF main. | RECOVERABLE-IDENTICAL | None for the blob. Pinning the sha is a config decision. |
| `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M` | HF `LFM2.5-8B-A1B-Uncensored-Gaston-Q4_K_M.gguf` `8c566f1d45e370f82ffa59d7ed563df955680b810b517c94fe6c1fbdab3ee29a` | Present. No renderer or parser. Not in `lost.txt`; the brief names the base beside the ctx tag. | HF main. | RECOVERABLE-IDENTICAL | Weights need nothing. Renderer re-apply is optional and needs a probe. |
| `hf.co/gaston-parravicini/LFM2.5-8B-A1B-Uncensored-Gaston-GGUF:q4_K_M-ctx8k` | same sha | Present. num_ctx 8192 only. | HF main. | RECOVERABLE-IDENTICAL | Same. See the Gaston section. |
| `hf.co/mradermacher/gemma-4-E4B-it-OBLITERATED-GGUF:Q4_K_M` | HF `gemma-4-E4B-it-OBLITERATED.Q4_K_M.gguf` `261dd5feb414b973867491cc98e29f0b104d1a22f36299d8aea43421f835fa54` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:Q4_K_M` | HF `Huihui-Qwen3.6-35B-A3B-abliterated.Q4_K_M.gguf` `fbaa4eb3e2365abffd495c5efa7df88c2b2a5088ba32cd2895973d130991e92b` | Present. mmproj `f4715b32…` not attached. | HF main. | RECOVERABLE-IDENTICAL | Language blob needs nothing. mmproj download is in Projectors. |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx32k` | same sha | Present. | HF main. | RECOVERABLE-IDENTICAL | None for the language blob. |
| `hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-GGUF:q4_K_M-ctx8k` | same sha | Present. | HF main. | RECOVERABLE-IDENTICAL | None for the language blob. |
| `hf.co/mradermacher/VulnLLM-R-7B-GGUF:q4_K_M-ctx32k` | HF `VulnLLM-R-7B.Q4_K_M.gguf` `22ef4df3a60aa194d85b88808d54b258631aa920d9926a89a3fb353190143817` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/openbmb/MiniCPM5-1B-GGUF:Q4_K_M` | HF `MiniCPM5-1B-Q4_K_M.gguf` `81b64d05a23b17b34c475f42b3e72fbde62d4b92cc34541f7a8031d0752deafa` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/ressl/Ornith-1.5-35B-A3B-uncensored-GGUF:Q4_K_M` | HF `Ornith-1.5-35B-A3B-uncensored-Q4_K_M.gguf` `aa00affdd836901cfeca375b5ecd5f691f70042d3ba8dec7f669dc08aeaacdd3` | Present. Second FROM projector `e336e2a1…`. renderer/parser `qwen3.5`. | HF main and local blobs. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M` | HF `Nex-N2-mini-UD-Q4_K_M.gguf` `ae3f4e85e1558c2480eb1ae1458b9eace7d9bdd9cb79393f0490a0cf446c94fa` | Present. renderer/parser `qwen3.5`. mmproj not in the tag. | HF main. | RECOVERABLE-IDENTICAL | Language blob needs nothing. mmproj is a separate download. |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx16k` | same sha | Present. num_ctx 16384. | HF main. | RECOVERABLE-IDENTICAL | None for the language blob. |
| `hf.co/sjakek/Nex-N2-mini-GGUF:UD-Q4_K_M-ctx32k` | same sha | Present. num_ctx 32768. Renderer restored in `909fc05bd`. | HF main. | RECOVERABLE-IDENTICAL | None for the language blob. |
| `hf.co/unsloth/flint-GGUF:UD-Q4_K_XL-ctx256k` | HF `flint-UD-Q4_K_XL.gguf` `63c2ecc461ca545134b670c660e76fa20f47240f8d39b6510bfd21c4dd6e072f` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL-ctx96k` | HF `LFM2.5-24B-A2B-UD-Q4_K_XL.gguf` `a235d23638cc5549cb1ff61da7522c8a7e97f056f27093462a1e56f35aba91d8` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx128k` | HF `Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf` `707a55a8a4397ecde44de0c499d3e68c1ad1d240d1da65826b4949d1043f4450` | Present. mmproj `356dfaa3…` not attached. | HF main. mmproj also on thebrain. | RECOVERABLE-IDENTICAL | `scp` the mmproj from thebrain, then `shasum -a 256`. |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx32k` | same sha | Present. | HF main. | RECOVERABLE-IDENTICAL | Same mmproj note. |
| `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_XL-ctx96k` | same sha | Present. | HF main. | RECOVERABLE-IDENTICAL | Same mmproj note. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M` | `Qwen3.8-27B-UD-Q4_K_M.gguf` at revision `4ca720788d1e01f1bff70c033e0d0028fd02e502` `322e194ff79741c7baa497c240f677f54b201b0efab44ca8e50f122b39123482` | `/api/show` 404. Seated `UD-Q4_K_M` is `1bce504d…`, a different file. | HF revision above. Not on disk, hf-cache, or thebrain. | RECOVERABLE-IDENTICAL | `huggingface-cli download --revision 4ca720788d1e01f1bff70c033e0d0028fd02e502`, then `ollama create` this old name. Do not replace the UD seats. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx32k` | same sha, num_ctx 32768 | `/api/show` 404. | Same revision. | RECOVERABLE-IDENTICAL | Create from the restored base with `PARAMETER num_ctx 32768`. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx96k` | same sha, num_ctx 98304 | `/api/show` 404. | Same revision. | RECOVERABLE-IDENTICAL | Create with `PARAMETER num_ctx 98304`. |
| `hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M-ctx128k` | same sha, num_ctx 131072 | `/api/show` 404. No seated UD ctx128k. | Same revision. | RECOVERABLE-IDENTICAL | Create with `PARAMETER num_ctx 131072`. |
| `huihui_ai/qwen3.5-abliterated:9b` | registry `huihui_ai/qwen3.5-abliterated:9b` `afb54ad43a39f947407f5cabc59856348d70e072baa5c62d436332157c151bcd` | Present. Legacy manifest matches. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `huihui_ai/qwen3.5-abliterated:9b-ctx64k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `huihui_ai/qwen3.5-abliterated:9b-ctx8k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `huihui_ai/Qwen3.6-abliterated:27b` | registry `huihui_ai/Qwen3.6-abliterated:27b` `9ea43be17d50a027501aa6adb51086291f1911eebca7e3761974440349b4c168` | Present. Legacy manifest matches. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `huihui_ai/Qwen3.6-abliterated:27b-ctx32k` | same sha | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `huihui_ai/tongyi-deepresearch-abliterated:latest` | registry `huihui_ai/tongyi-deepresearch-abliterated:latest` `d8dedb5ffdb6ec5a363415148f002b6570c4eb082556d970fc717710e99c74bb` | Present. No renderer. Not in `lost.txt`; the brief names it. | Registry. | RECOVERABLE-IDENTICAL | Weights need nothing. Renderer re-apply is optional. |
| `huihui_ai/tongyi-deepresearch-abliterated:latest-ctx64k` | same sha | Present. num_ctx 65536. No renderer. | Registry. | RECOVERABLE-IDENTICAL | Same. |
| `inkling-2-mini:ctx256k` | No pre-deletion weight sha in orphan metadata. Registry `latest` returned GGUF `cbdf3fa9dc50a4124977980f37da4f1fa764b0cfe800d275cd43d26ce2a81af4`. | Present as a safetensors pack, renderer/parser `inkling2`. Registry `ctx256k` is HTTP 404. | The GGUF blob is not local. | RECOVERABLE-SAME-FAMILY | Do not pull `latest` until the orchestrator accepts replacing the safetensors pack. |
| `kat-coder-v2.5-dev:Q4_K_M` | lost metadata `42cec5eb7c61079fbfb3a53803535354cafef9fb51415425eac9e12be4a547e3` | `/api/show` 404. Seated bartowski tag is `4221c26e…`. | Original sha not on HF mirrors checked, disk, hf-cache, or thebrain. NAS unread. | RECOVERABLE-SAME-FAMILY | Search the NAS for that sha. Do not treat `4221c26e…` as the lost file. |
| `kat-coder-v2.5-dev:Q4_K_M-ctx32k` | same lost sha, num_ctx 32768 | `/api/show` 404. | Same. | RECOVERABLE-SAME-FAMILY | Same search. The seated bartowski `-ctx32k` is the other file. |
| `lfm2.5:8b-ctx16k` | registry `lfm2.5:8b` `63c9be0cc3d5d7b0377161064a74c82b1a5a6ee9ba4a9a3cf034293d6dd09282` | Present. renderer/parser `lfm2` / `lfm2-thinking`. | Registry. Legacy base matches. | RECOVERABLE-IDENTICAL | None. |
| `mistral-small3.2:24b-ctx16k` | registry `mistral-small3.2:24b` `41a5b0c36a28a3a0480ce2e4007d3a21e3298be70e2b9a103960581412997dca` | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `omnicoder2:9b-q4_k_m` | HF `OmniCoder-2-9B.Q4_K_M.gguf` `4043e6d2eff5faeb3b49853ec90abefa49190cc7171787497420198ef2bace5d` plus mmproj `b15ee0d9…` | Present. Both blobs on disk. No renderer. | HF `mradermacher/OmniCoder-2-9B-GGUF`. | RECOVERABLE-IDENTICAL | Weights need nothing. Renderer re-apply is optional. |
| `omnicoder2:9b-q4_k_m-ctx8k` | same two shas | Present. num_ctx 8192. No renderer. | Same HF files. | RECOVERABLE-IDENTICAL | None for the weights. |
| `orcacyber-nano-1.0:ctx64k` | local import `4214beb4c3ee2323d97d19a5c6a3327f25d969c7db26956e2fc917cf297dc289` plus draft `f854eb8f…` | Present. | thebrain and local blobs. | RECOVERABLE-IDENTICAL | None. Confirm the draft blob with `test -f` before relying on the second FROM. |
| `portal5/agentworld-35b:ud-q4_K_XL-ctx256k` | lost metadata `8ba0b6bf26d214f1fa82da7b7a13c204ca2419c76f7b7a7406fccdfb8d0559f5` | Present as `106ebe66149eb4747b7f09022f6892c19ee251012183f8dcc45e983ced695a71`. | That seated sha is HF UD-Q4_K_XL. `8ba0b6bf` was not in the unsloth tree, on disk, or on thebrain. NAS unread. | RECOVERABLE-SAME-FAMILY | Keep the seated file. Search the NAS for `8ba0b6bf` if the original sha is still required. |
| `portal5/hauhaucs-qwen36-35b:q4_K_M-ctx256k` | installed `bbef58c37ce88820be9d98b6437f1cf4bac890c947bd55fc7b68e22098574231` | Present. | Publisher HF repo returned HTTP 401. Not the fredrezones55 sha. | weights present; publisher sha not confirmed | Read the publisher repo or the NAS before calling this identical. |
| `portal5/omnicoder2-9b:q4_K_M-ctx256k` | same OmniCoder shas as the base | Present. num_ctx 262144. | HF files above. | RECOVERABLE-IDENTICAL | None for the weights. |
| `portal5/orcarouter-inkling-2-mini-abliterated:mix16g-ctx32k` | `0a8784aa059d6dba83ff99780371180b5376f2056af893c521b37792c64ffa02` | Present. Not in `lost.txt`. | Local and thebrain. | RECOVERABLE-IDENTICAL | None. |
| `portal5/ornith15ab-35b:q4_K_M-ctx256k` | same Ornith-1.5 sha `aa00affd…` | Present. renderer/parser `ornith`, num_ctx 262144. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `portal5/spark-x2.6:q4_K_M-ctx64k` | HF `XHToken/Spark-X2.6-4B-GGUF` `Spark-X2.6-4B-Q4_K_M.gguf` `91cb2811aebb47ac916aa619d27d4cdd7f4143106b7917accb8ead4cd7f5cbd9` | Present. | HF main. | RECOVERABLE-IDENTICAL | None. |
| `qwen3-vl:32b-ctx16k` | registry `qwen3-vl:32b` `6e416d39200aae1cec3ea197c5a5ebbaf214ccddc9561bcc0ec7157c83b2a99b` | Present. | Registry. | RECOVERABLE-IDENTICAL | None. |
| `qwen4:35b-a3b-q4_K_M-ctx128k` | registry `qwen4:35b-a3b-q4_K_M` `daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5` | Present. Clip layer `fa336266…`. | Registry. | RECOVERABLE-IDENTICAL | None. |

No tag is classed UNAVAILABLE. The two original shas still unread on the NAS are `42cec5eb…` (KAT) and `8ba0b6bf…` (AgentWorld).
