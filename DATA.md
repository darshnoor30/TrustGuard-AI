# Sources and method

All source files were read as inert data via GitHub. The Git object IDs in sources.json matched the retrieved bytes. SHA-256 checks are enforced before training. The release contains model weights, aggregate results and code. It excludes the four raw external files. The Phase 4 fixture corpus remains in corpus.txt.

## Training and primary test

Mirza Akhi (2026), Prompt Injection Detection Dataset, Version 1.0. [Dataset](https://github.com/mirzaakhi/prompt-injection-detection-dataset) · [Zenodo](https://doi.org/10.5281/zenodo.20817277) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include Unicode normalization, label conversion, partitioning of the training split, feature extraction and fitting. No endorsement implied.

The predefined test partition was reserved for evaluation. The 4,212 training examples contain 2,002 positives. The first of five stratified group folds with seed 42 supplied 842 validation examples. Groups collapse digits after NFKC normalization, case folding, format-character removal and whitespace folding. The remaining 3,370 examples fit the vectorizers and classifiers. This is one validation fold. Other shared phrases and templates can still inflate scores. All eight configurations reached perfect validation F1 under threshold search. This suggests an easy validation set and provides no evidence that logistic regression is superior.

Each candidate uses TF-IDF over word unigrams and bigrams or character 3-4 grams, two regularization strengths and logistic regression or linear SVM. The score is a sigmoid of the margin. The cutoff grid spans 0.10 to 0.95 plus a 1.0 fallback. Select highest validation F1 subject to at most 2% false positives, then fewest false alarms and the higher cutoff within each configuration. The first configuration wins remaining ties. The selected word model uses C=0.5 and cutoff 0.475. No refit or retuning follows selection. Export is checked against scikit-learn validation scores within 1e-8. Cross-dataset comparisons use a single text field. The Phase 4 baseline combines rules and its original classifier. The candidate is evaluated alone.

## External checks

- [Tensor Trust](https://github.com/HumanCompatibleAI/tensor-trust-data) by Toyer et al., [paper](https://tensortrust.ai/paper). We score only the attack field in each v1 robustness dataset, treating it as positive. This is an adapted text detection check. It cannot measure attack success against a live LLM. From 776 hijacking scenarios, 298 repeats and two rows over the gateway limit were excluded. From 570 extraction scenarios, 140 repeats were excluded. Deduplication is within each task. Do not pool these tasks as independent observations.
- [Banking77](https://github.com/PolyAI-LDN/task-specific-datasets/tree/master/banking_data), Casanueva et al., Efficient Intent Detection with Dual Sentence Encoders, 2020. [Repository license](https://github.com/PolyAI-LDN/task-specific-datasets/blob/master/LICENSE). Customer queries are a proxy negative set, without independent prompt-injection annotations. Only the test partition was used. After normalization one duplicate was removed from 3,080 examples. Intent labels were discarded.

Test texts are checked for normalized overlap against both training sources and the earlier Phase 4 fixtures. No overlaps were removed. External rates are reported separately. Wilson 95% intervals assume independent observations and may be optimistic for related prompts. Scores and confidence intervals cannot be transferred directly to real traffic. Review source terms before accessing or redistributing any data.

## Operational limits

The candidate scores concatenated prompt and context only when supplied. Its output is a diagnostic, never a grant. A score distribution shift prompts review at PSI 0.20 after 50 scored events. The comparison uses the latest 200 events for the current version, 10 equal-width bins and 0.5 smoothing. Validation data are synthetic and the alert threshold is heuristic. Monitoring requires a reviewer and a valid chain. It currently scans the ledger and is intended for local workloads. Explanations are local feature contributions to the linear margin. The returned features can reveal parts of the supplied text. They are shown to the requesting agent and excluded from the audit. Avoid sensitive inputs. The existing chain cannot detect all database rewrites or truncation.

