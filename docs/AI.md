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
