# Local models and hardware measurement

The Mac reported an Apple M1 Pro with ten CPU cores, 16 GiB unified memory, and macOS 27.0.1 arm64. Available disk before installation was 655,272,244 KiB (about 625 GiB). The initial host sample reported 61% system-wide free memory and 154.5 MiB of swap in use. Ollama 0.40.18 reported 11.8 GiB available to Metal at startup. The existing Qwen2.5 1.5B GGUF Q4_K_M artifact was copied into a private model cache.

## Exact artifacts and expenditure

| Artifact | Published bytes | New stored layer bytes including registry envelope | License |
| --- | ---: | ---: | --- |
| `qwen3:4b` | 2,497,293,931 | 2,497,294,790 | Apache-2.0 |
| `gemma4:e2b-it-q4_K_M` | 4,587,156,505 | 4,587,158,057 | Apache-2.0 |

Total new layers were **7,084,452,847 bytes**. Application-layer byte counts come from exact verified descriptors and observed stored file sizes. HTTP, TLS and any transport overhead were not metered. Both tags were pulled sequentially from the Ollama public registry. Each pull reported SHA-256 verification and success. Ollama 0.40.18 stores the corresponding registry document as an extra layer in its native manifest. We verified the exact original manifest hashes, all installed descriptors, their local sizes and stored Apache license layers. No larger tag was substituted or installed. Paid service expenditure was **$0**. No external inference ran.

| Artifact | Official registry manifest SHA-256 | Installed manifest SHA-256 |
| --- | --- | --- |
| Qwen3 4B | `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7` | `31d9857b5705086d352d4d6db04e86c5d0f6a2b5d59a4dc7ce5cdb271ccf9141` |
| Gemma 4 E2B GGUF | `b37049369adfe3d2b653af0ab301a062ca5cbe96ace6aa0d3f2559ee9b563fc2` | `9697b22037d77262e15dec7eaf77cabba945572bf1ce097354478c684a54110d` |

[Ollama Qwen3 artifact](https://ollama.com/library/qwen3:4b) · [Qwen publisher license](https://huggingface.co/Qwen/Qwen3-4B) · [Ollama GGUF Gemma artifact](https://ollama.com/library/gemma4:e2b-it-q4_K_M) · [Google publisher license](https://huggingface.co/google/gemma-4-E2B-it)

## Measured one-model co-load

The 4,096-context measurement returned one installed model at a time. Each trial opened the actual built React app in Chromium. It started a fresh FastAPI dashboard job on the synthetic coffee workbook and queried the selected model through the real chat endpoint. At all three model settings the dashboard completed and reconciled 297 demand units, 165 paid hours, $3,354 modeled wages and zero uncovered intervals. All four live chat operations per tag were accepted. The three later calls were sampled while the dashboard was still evaluating forecasting candidates. This is a short interactive workload with verified optimizer completion. The measurements do not establish long-run throughput or overlap with every solver phase.

| Model | Model load at 4,096 | Reported allocation at 2,048 → 4,096 | Runner RSS at 4,096 | Minimum sampled free memory during calls | Median of three later full app calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 1.5B | 0.54 s | 1.109 → 1.169 GB | 1,236,592 KiB | 52% | 525 ms |
| Qwen3 4B | 0.80 s | 2.876 → 3.182 GB | 3,196,288 KiB | 38% | 796 ms |
| Gemma 4 E2B GGUF | 2.89 s | 0.256 → 0.292 GB | 3,927,248 KiB | 34% | 638 ms |

Values are the repeat receipt with operating-system RSS enabled. An earlier valid co-load run measured 4,096 load durations of 0.54, 0.80 and 2.39 seconds. Both runs unloaded each model before loading the next. Load durations follow an earlier 2K load of the same model and can include warmed filesystem state. The API reports changes in allocated buffers when context changes. Gemma’s Ollama allocation is much smaller than the operating-system runner RSS and does not represent total model memory. RSS, allocation and unified memory are distinct measures and cannot be added. System-wide swap had already reached about 1.0 GiB after sequential model experiments and stayed essentially flat during each co-load run. A single system snapshot cannot attribute earlier swap changes to one model.

The Python socket audit observed 114 app connection attempts, all on loopback port 11661. The test app explicitly disabled Gemini. The Ollama daemon independently reported its cloud features disabled. This records the tested product and daemon configuration on a local run.

## Reuse

Model weights are stored in the Git-ignored `outputs/local-models/edelman-local-intelligence/` cache. Point `OLLAMA_MODELS` at this cache before starting Ollama. Use `OLLAMA_NO_CLOUD=1`, a loopback listener, one loaded model and one generation slot. The product works with `WPA_CHAT_PROVIDER=disabled` and without cached weights. Do not bundle model weights in the source archive. The evidence folder includes the verified manifests, installation descriptors, host receipts, and both co-load records. [Probe](../../examples/edelman_local_coload.mjs) · [Local-only Ollama controls](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)
