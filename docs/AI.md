# AI, data science and RAG specification

## Dataset and EDA
Use the [verified Bitext snapshot](DATASET.md) with 26,872 examples and 27 intents. Inspect instruction, intent, category, response and other available fields. Use instruction text as classifier input; intent as target. Do not leak response or category into features. Record missing values, duplicates, text length, vocabulary, class distribution and template effects. Build reproducible ~70/15/15 train/validation/test splits with group-aware duplicate control and class balance where feasible. Fit vocabulary and TF-IDF only on training data. Keep the test split untouched until decisions are frozen; add manually reviewed realistic and out-of-domain examples.

## Model development
1. TF-IDF + Logistic Regression and 2. TF-IDF + Linear SVM: scikit-learn pipelines, training-fold CV, hyperparameter search, validation error analysis and versioned serialization. Calibrate SVM scores if used as probabilities.
3. PyTorch LSTM: tokenize, build training vocabulary, pad/mask sequences, embedding, LSTM, dropout, linear output logits. Cross-entropy, Adam/AdamW, DataLoader, forward/backprop, validation loop, early stopping and checkpointing. Avoid padding-dependent final states; use packed sequences or correct masking.
4. DistilBERT: pretrained tokenizer, truncation, attention masks, classification head, transfer learning, fine-tuning, validation and checkpoints. CPU smoke tests; optional GPU for full training. Compare with simpler models rather than assuming transformers win.

Track dataset and split versions, seeds, dependency versions, hyperparameters and artifact hashes. Evaluate accuracy, macro/weighted F1, per-class precision/recall, confusion matrices, training curves, calibration (ECE/reliability diagram), p50/p95 latency and model size. Use validation-based confidence threshold selection, including coverage vs error and out-of-domain checks. Report final test metrics and limitations without fabricating data. Load selected trusted artifacts at startup; use inference mode and bound concurrency.

## Other intelligence modules
- Sentiment: pretrained classifier evaluated on separately labeled support examples; do not infer intent labels as sentiment truth.
- Priority: transparent rules using urgency, intent and context; sentiment is only a weak signal. Train a supervised model later only if validated labels exist.
- Routing: intent-to-department mapping; uncertain and sensitive cases escalate.
- Similar tickets: sentence embeddings and cosine similarity restricted by access rights.
- Human feedback: label corrections and response edits logged for offline review; no automatic retraining from unverified feedback.

## RAG

See [Phase 6 local search and evaluation](RAG.md#offline-evaluation) for the implemented scope, decision rule and measured results. The design goals follow.

Simulated, versioned policies for refunds, shipping, payments, returns, cancellation, account management and FAQs. Ingestion: validate supported files, extract text, clean, chunk with configurable overlap, attach doc/version/chunk IDs, embed with Sentence Transformers and build FAISS. Maintain a metadata map in PostgreSQL; atomically replace indexes and exclude inactive documents. Query: embed, retrieve top-k, apply validated relevance thresholds, construct a bounded prompt, call configurable LLM (Ollama locally or external API), return draft and cited chunk identifiers. Validate cited source IDs and review factual support; never equate similarity with correctness. Treat retrieved content as untrusted and keep policy constraints separate. Do not invent order status, promise refunds or perform account actions. Abstain when evidence is inadequate; require human approval by default. Add hybrid search/reranking only if measured benefit justifies it.

Build a reviewed retrieval/answer test set with relevant policy IDs, reference answers, unanswerable queries and injection-like inputs. Evaluate recall@k, precision@k, MRR, correctness, faithfulness, citation accuracy, abstention and latency. Human review is the reference for a representative sample; LLM judging can supplement, not replace it.

## Business measures
Correct routing, draft acceptance, escalation, incorrect automation and resolution time. Define denominators and distinguish simulated results from live usage. Report data limitations and failures. Never claim simulated performance represents a real company's savings.

## Phase 2 reproduction

After the README quick start, run from the project root with Python 3.12.

```sh
uv run --locked python -m scripts.prepare_bitext
sha256sum configs/splits.v1.json docs/SPLIT_REPORT.md data/processed/bitext.v1.csv > .cache/splits.sha256
uv run --locked python -m scripts.prepare_bitext
sha256sum -c .cache/splits.sha256
uv run --locked pytest -q
uvx ruff@0.17.7 check scripts tests
uvx ruff@0.17.7 format --check scripts tests
```

The [audit](SPLIT_REPORT.md) reports per-intent counts. The [manifest](../configs/splits.v1.json) maps zero-based source record positions to group IDs (minimum position) and groups to splits. Regeneration overwrites these outputs. Version any new split policy separately. Only the ignored local CSV contains cleaned instructions (Unicode NFKC and collapsed whitespace) and labels alongside assignment metadata.

Grouping uses case-folded word tokens with digit runs replaced by zero. Across all labels, link pairs sharing at least 85% of the union of their distinct tokens and keep connected components together. This heuristic captures small template edits but can merge different word orders or miss paraphrases. Frequency ordering only accelerates pair lookup. Repetitions are retained within groups and may overweight common templates. No learned features are fitted.

With seed 42, shuffle ties and allocate largest groups first to minimize the increase in squared deviations from each intent's 70/15/15 targets. Reserve test rows for final evaluation. Regeneration produced identical hashes for all three outputs. All 29 tests and both Ruff checks passed after correcting lint findings.

## Phase 3 intent baselines

Run after Phase 2 with Python 3.12.14. The loader checks both v1 input hashes and rejects test requests. Use only trusted local Joblib artifacts. Hash checks detect drift but cannot authenticate a replacement training directory.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
uv sync --locked
uv run --locked python -m ml.training.baselines
uv run --locked python -m ml.evaluation.baselines
uv pip check
uv run --locked pytest -q
uvx ruff@0.17.7 check scripts ml tests
uvx ruff@0.17.7 format --check scripts ml tests
```

Training uses 18,809 instructions. Word unigrams and bigrams capture individual terms and short phrases. Each training fold fits its own sublinear TF-IDF features. Three stratified group folds (seed 42) compare C = 1 and 4 by mean macro F1 so each intent has equal weight. Both selected 4. Training refits each pipeline on the full training partition and writes it to ignored `artifacts/baselines/v1/`. Rerunning replaces those files. Evaluation reloads each pipeline and writes [per-class metrics, confusion matrices and provenance](baselines.v1.json). Matrix rows are actual labels and columns are predictions.

| Model | CV macro F1 | Validation accuracy | Macro F1 | Weighted F1 | Errors / 4,035 |
|---|---:|---:|---:|---:|---:|
| Logistic regression | 0.99143 | 0.98885 | 0.98888 | 0.98885 | 45 |
| Linear SVM | 0.99253 | 0.98934 | 0.98935 | 0.98932 | 43 |

The SVM made two fewer errors overall but misclassified 14 cancellations as order changes versus 12 for logistic regression. Both also confused account creation with deletion (7 SVM, 8 logistic) and invoice retrieval with invoice checks (7 SVM, 8 logistic). These three pairs explain 28 errors for each model. Require human review before account or order actions. The small overall gap and synthetic templates limit conclusions about real tickets. No SVM scores were treated as probabilities. The 4,028 holdout examples remain reserved.

All 33 tests passed. Joblib 1.5.2 emitted nine NumPy 2.5 deprecation warnings during reload tests. Both saved pipelines loaded successfully.

## Phase 4 CPU smoke experiments

After Phase 2, use the optional neural dependencies. The pinned [DistilBERT base uncased model](https://huggingface.co/distilbert/distilbert-base-uncased/tree/12040accade4e8a0f71eabdb258fecc2e7e948be) declares Apache-2.0. Keep its files local. Wait for the download to finish before training. The script verifies the upstream weight digest.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
uv sync --locked --extra neural
mkdir -p .cache/distil
for f in config.json vocab.txt tokenizer.json tokenizer_config.json model.safetensors; do curl -fsSL --retry 2 "https://huggingface.co/distilbert/distilbert-base-uncased/resolve/12040accade4e8a0f71eabdb258fecc2e7e948be/$f" -o ".cache/distil/$f" || exit 1; done
sha256sum .cache/distil/model.safetensors
uv run --locked --extra neural python -m ml.training.neural lstm
uv run --locked --extra neural python -m ml.training.neural distilbert
uv run --locked --extra neural pytest -q
uv pip check
uvx ruff@0.17.7 check scripts ml tests
uvx ruff@0.17.7 format --check scripts ml tests
```

Seed 42 selects four training and two validation examples per intent. Two epochs exercise gradient updates, validation and checkpoint reload. The LSTM uses the last non-padding state and a training-only vocabulary. DistilBERT fine-tunes all layers with a new classification head. Both use AdamW and cross-entropy. The minimum validation loss selects the checkpoint. Run metadata and curves live under ignored `artifacts/neural/v1/smoke/`. The optional `--full` flag selects the complete training and validation partitions with patience two and separate outputs. It never accesses the test partition.

The new lockfile changes provenance. Rerun Phase 3 training before evaluating saved baselines under this lock. The published Phase 3 metrics refer to commit 7642bd7.

Both CPU smoke runs saved and reloaded checkpoints. Validation loss fell from 3.246 to 3.190 for LSTM and 3.266 to 3.212 for DistilBERT. The first transformer attempt rejected a partial download and succeeded after SHA-256 verification. These small samples verify execution only. All 36 tests passed with nine existing Joblib deprecation warnings. Dependency, lint and format checks passed. See the full comparison below for subsequent results.

## Phase 4 full comparison

The results below describe the original training environment at `94848e1`. Phase 7 updates the CPU dependencies and uses the Transformers bidirectional mask helper and the complete final block before selecting CLS. The equivalence test still compares the cached path with standard inference. The [release check](RELEASE.md) used the existing checkpoint without retraining, changing thresholds or rescoring the holdout.

Use the CPU setup and pinned files above. The following commands document the v1 run. The evaluator creates immutable-by-default reports and refuses to overwrite them. For a separate experiment assign new report paths and version the decision before any new holdout use.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
uv run --locked --extra neural python -m ml.training.neural lstm --full
uv run --locked --extra neural python -m ml.training.baselines
uv run --locked --extra neural python -m ml.training.neural distilbert --full
uv run --locked --extra neural python -m ml.evaluation.final
# Review the frozen selection before the one-time comparison.
uv run --locked --extra neural python -m ml.evaluation.final --final
uv run --locked --extra neural python -m ml.evaluation.curves
uv run --locked --extra neural pytest -q
uv pip check
uvx ruff@0.17.7 check scripts ml tests
uvx ruff@0.17.7 format --check scripts ml tests
```

All four candidates use the same 18,809 training records. Both neural runs use batches of 64, gradient clipping at 1 and AdamW. LSTM uses a learning rate of 0.003. For the two-core CPU run, DistilBERT caches the embeddings and first five frozen blocks in memory and fine-tunes the final block and classification head at 0.0002. Only the final CLS query contributes to classification. A small offline test checks the optimized path against the complete forward pass. Evaluation uses standard inference.

Choose the highest macro F1 across all 4,035 validation records. The same validation set also guides neural early stopping, so only the final holdout gives an independent comparison. For each candidate minimize log loss over one group-separated half of validation by fitting a positive temperature to logits or SVM margins. On the other half choose the lowest candidate threshold with at least 100 retained predictions and at most 0.5% observed error. Abstain on all if no threshold qualifies. This empirical target offers no guarantee on future tickets. Five unrelated synthetic prompts probe obvious failures. Keep human review mandatory for actions.

[Selection](selection.v1.json) records decision parameters, model hashes, size in bytes, validation results and warm single-example p50/p95 milliseconds on the first 100 validation rows. [Final comparison](holdout.v1.json) records the selection hash and fixed-policy results. ECE weights absolute confidence gaps by frequency in ten equal-width bins. Each bin stores index, count, mean top confidence and accuracy. Unscaled SVM softmax is only a diagnostic. Coverage is the fraction meeting the threshold. Accepted error is measured within that subset.

![Loss and reliability charts](curves.v1.svg)

| Model | Validation macro F1 | Holdout accuracy | Holdout macro F1 | Errors | Calibrated ECE |
|---|---:|---:|---:|---:|---:|
| Logistic regression | 98.89% | 98.46% | 98.47% | 62 | 0.00888 |
| Linear SVM | 98.94% | 98.63% | 98.64% | 55 | 0.00877 |
| LSTM | 98.58% | 98.31% | 98.30% | 68 | 0.00534 |
| DistilBERT | 99.36% | 99.16% | 99.16% | 34 | 0.00397 |

DistilBERT won on validation before opening the 4,028-row holdout. It made 21 fewer holdout errors than the SVM but measured 32.1 ms median CPU latency versus 0.44 ms for SVM. Five cancellations became order changes and five invoice requests became invoice checks. At the frozen 0.70 threshold, 4,006 predictions qualified, with 22 errors (0.55%, above the validation target). Two of five unrelated prompts also passed. Keep predictions advisory. Synthetic templates and the small probe set limit generalization. Do not retune on these results.

The first full transformer invocation failed before fitting because of a local variable name collision. After aliasing the cached encoder helper, all three epochs completed. LSTM stopped after eight epochs and selected epoch six. DistilBERT selected epoch three. All 39 tests passed with nine Joblib deprecation warnings. Dependency, lint, formatting, selection hash, SVG parsing and confusion matrix totals passed verification.

## Local training reports

To reproduce the comparison on a fresh checkout while retaining the published
benchmarks, run the following in Bash before the baseline and full comparison
commands above. Keep the variable set for evaluation and curve generation.

```sh
mkdir -p artifacts/reports/v1
export USE_LOCAL_REPORTS=1
```

This changes the report directory from `docs/` to `artifacts/reports/v1/`.
Weights still use the standard training paths. Training replaces those weights,
so preserve any existing checkpoints separately before retraining. The final
evaluator refuses to overwrite an existing selection or holdout report.

After both local reports exist, if DistilBERT won validation, add
`USE_LOCAL_REPORTS=1` to the private `.env` and restart the API with the
neural or RAG dependencies. The API uses the local selection for checkpoint
verification, calibration and routing, and serves the matching local metrics.
The default remains the published selection. Switching back also requires
restoring the checkpoint matching that selection.
