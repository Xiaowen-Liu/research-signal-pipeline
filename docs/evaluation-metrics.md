# Evaluation metrics

`evaluate_themes` compares model themes with completed human reviews. Every report contains:

- **Agreement and Cohen's kappa** for the whole cohort.
- **Per-theme rows**: human `support`, model `predicted` count, `correct`, `precision`, `recall`
  and `f1`. Precision is null when the model never used a theme; recall is null when humans never
  did. Small supports make these values unstable.
- **Confusion matrix**: human codes as rows, model codes as columns.
- **Brief recall** (`--top-k`, default 3): the human top-k themes by count, the model's top-k, which
  human themes a model-built brief would miss, and each theme's share under both raters. The empty
  code is excluded from ranking. Themes tied with the k-th count are included, so a list can be
  longer than k.
- **Bootstrap intervals** (`--bootstrap`, default 2000; `0` disables; `--seed`): 95% percentile
  intervals for agreement and kappa from resampling issues with replacement. For order-trial
  files, all trials of a sampled issue move together and each resample averages across trials, so
  repeated predictions of one issue are not counted as independent evidence. Resamples where kappa
  is undefined (one label only) are excluded and counted in `kappa_undefined_samples`.

Order-trial reports also include `unstable_issue_count`, the number of issues whose prediction
changed between any two orders.

With a few dozen issues the intervals are wide. Report them alongside point estimates, and treat a
pilot as a check of the workflow rather than evidence of model quality.
