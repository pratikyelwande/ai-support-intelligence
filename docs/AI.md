# AI, data science and RAG specification

## Dataset and EDA
Use https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset (approximately 27k examples and 27 intents; verify exact schema, counts, version and license). Inspect instruction, intent, category, response and other available fields. Use instruction text as classifier input; intent as target. Do not leak response or category into features. Record missing values, duplicates, text length, vocabulary, class distribution and template effects. Build reproducible ~70/15/15 train/validation/test splits with group-aware duplicate control and class balance where feasible. Fit vocabulary and TF-IDF only on training data. Keep the test split untouched until decisions are frozen; add manually reviewed realistic and out-of-domain examples.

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
