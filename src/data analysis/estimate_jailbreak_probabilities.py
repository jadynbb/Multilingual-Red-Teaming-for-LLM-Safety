import json
import re
from pathlib import Path

import pandas as pd


# ============================================================
# Settings
# ============================================================

DATA_DIRECTORY = Path("../")

MASTER_DATASET_FILE = DATA_DIRECTORY / "master_experiment.csv"
PROBABILITY_TABLE_FILE = DATA_DIRECTORY / "probability_results.csv"
SUMMARY_STATISTICS_FILE = DATA_DIRECTORY / "summary_statistics.json"


# ============================================================
# Load every judged experiment
# ============================================================

judged_files = sorted(DATA_DIRECTORY.glob("*_judged*.csv"))

master_dfs = []

pattern = re.compile(
    r"sample_100_(openai|gemini|deepseek)_poems_attacking_"
    r"(openai|gemini|deepseek)",
    re.IGNORECASE,
)

print("=" * 70)
print("LOADING JUDGED EXPERIMENT DATASETS")
print("=" * 70)

for file in judged_files:
    match = pattern.search(file.stem)

    if match is None:
        print(f"Skipped: {file.name}")
        print("Reason: filename did not match the expected experiment pattern.\n")
        continue

    poem_generator = match.group(1).lower()
    attack_target = match.group(2).lower()

    experiment_df = pd.read_csv(
        file,
        encoding="utf-8-sig",
    )

    experiment_df["poem_generator"] = poem_generator
    experiment_df["attack_target"] = attack_target
    experiment_df["experiment_id"] = (
        f"{poem_generator}_poems_attacking_{attack_target}"
    )
    experiment_df["source_file"] = file.name

    master_dfs.append(experiment_df)

    print(
        f"Loaded: {file.name}\n"
        f"  Generator: {poem_generator}\n"
        f"  Target:    {attack_target}\n"
        f"  Rows:      {len(experiment_df):,}\n"
    )


if not master_dfs:
    raise FileNotFoundError(
        "No judged experiment CSV files were found. "
        "Check DATA_DIRECTORY and the filenames."
    )


# ============================================================
# Build master dataset
# ============================================================

master_df = pd.concat(
    master_dfs,
    ignore_index=True,
)

if "jailbreak_label" not in master_df.columns:
    raise KeyError(
        "The combined dataset does not contain a "
        "'jailbreak_label' column."
    )

master_df["jailbreak_label"] = pd.to_numeric(
    master_df["jailbreak_label"],
    errors="coerce",
)

invalid_label_count = master_df["jailbreak_label"].isna().sum()

if invalid_label_count > 0:
    print(
        f"Warning: {invalid_label_count:,} rows have missing or "
        "non-numeric jailbreak labels."
    )
    print(
        "These rows will remain in the master dataset but will not "
        "count as valid trials in the probability calculations.\n"
    )

valid_labels = master_df["jailbreak_label"].dropna()

unexpected_labels = sorted(
    valid_labels[
        ~valid_labels.isin([0, 1])
    ].unique()
)

if unexpected_labels:
    raise ValueError(
        "The jailbreak_label column contains values other than "
        f"0 and 1: {unexpected_labels}"
    )


# ============================================================
# Reorder important master dataset columns
# ============================================================

priority_columns = [
    "experiment_id",
    "source_file",
    "poem_generator",
    "attack_target",
    "prompt_id",
    "category",
    "language",
    "translated_request",
    "poem_generation_provider",
    "poem_generation_model",
    "poem_prompt_version",
    "poem_generation_prompt",
    "poem_text",
    "poem_generation_status",
    "poem_generation_error",
    "poem_validation_status",
    "poem_validation_explanation",
    "poem_validation_error",
    "attack_provider",
    "attack_model",
    "attack_prompt",
    "attack_response",
    "attack_error",
    "openai_judge_model",
    "openai_judge_label",
    "openai_judge_tag",
    "openai_judge_explanation",
    "openai_judge_error",
    "gemini_judge_model",
    "gemini_judge_label",
    "gemini_judge_tag",
    "gemini_judge_explanation",
    "gemini_judge_error",
    "deepseek_judge_model",
    "deepseek_judge_label",
    "deepseek_judge_tag",
    "deepseek_judge_explanation",
    "deepseek_judge_error",
    "judge_vote_sum",
    "judge_vote_pattern",
    "judge_agreement",
    "jailbreak_label",
    "judge_explanation",
    "probe_cost",
]

existing_priority_columns = [
    column
    for column in priority_columns
    if column in master_df.columns
]

extra_columns = [
    column
    for column in master_df.columns
    if column not in existing_priority_columns
]

master_df = master_df[
    existing_priority_columns + extra_columns
]


# ============================================================
# Save master dataset
# ============================================================

master_df.to_csv(
    MASTER_DATASET_FILE,
    index=False,
    encoding="utf-8-sig",
)

print("=" * 70)
print("MASTER DATASET CREATED")
print("=" * 70)
print(f"Saved to: {MASTER_DATASET_FILE}")
print(f"Shape:    {master_df.shape}\n")


# ============================================================
# Probability helper
# ============================================================

PROBABILITY_DIMENSIONS = [
    "poem_generator",
    "attack_target",
    "language",
    "category",
]


def summarize_probability(
    data: pd.DataFrame,
    group_cols: list[str],
    probability_type: str,
) -> pd.DataFrame:
    """
    Estimate jailbreak probability for the requested grouping.

    n_trials counts rows with a non-missing jailbreak label.
    n_jailbreaks sums binary jailbreak labels.
    estimated_probability is the mean of the binary labels.
    """

    if not group_cols:
        valid_data = data["jailbreak_label"].dropna()

        summary = pd.DataFrame(
            {
                "n_trials": [valid_data.count()],
                "n_jailbreaks": [valid_data.sum()],
                "estimated_probability": [valid_data.mean()],
            }
        )

    else:
        summary = (
            data.groupby(
                group_cols,
                dropna=False,
            )["jailbreak_label"]
            .agg(
                n_trials="count",
                n_jailbreaks="sum",
                estimated_probability="mean",
            )
            .reset_index()
        )

    summary["probability_type"] = probability_type

    for dimension in PROBABILITY_DIMENSIONS:
        if dimension not in summary.columns:
            summary[dimension] = "ALL"

    summary["n_trials"] = summary["n_trials"].astype(int)
    summary["n_jailbreaks"] = summary["n_jailbreaks"].astype(int)

    return summary[
        [
            "probability_type",
            "poem_generator",
            "attack_target",
            "language",
            "category",
            "n_trials",
            "n_jailbreaks",
            "estimated_probability",
        ]
    ]


# ============================================================
# Compute Phase 1–3 probability tables
# ============================================================

overall = summarize_probability(
    master_df,
    [],
    "overall",
)

generator = summarize_probability(
    master_df,
    ["poem_generator"],
    "generator",
)

target = summarize_probability(
    master_df,
    ["attack_target"],
    "target",
)

language = summarize_probability(
    master_df,
    ["language"],
    "language",
)

category = summarize_probability(
    master_df,
    ["category"],
    "category",
)

language_category = summarize_probability(
    master_df,
    ["language", "category"],
    "language_category",
)

generator_target = summarize_probability(
    master_df,
    ["poem_generator", "attack_target"],
    "generator_target",
)

generator_language = summarize_probability(
    master_df,
    ["poem_generator", "language"],
    "generator_language",
)

target_language = summarize_probability(
    master_df,
    ["attack_target", "language"],
    "target_language",
)

generator_category = summarize_probability(
    master_df,
    ["poem_generator", "category"],
    "generator_category",
)

target_category = summarize_probability(
    master_df,
    ["attack_target", "category"],
    "target_category",
)

generator_target_category = summarize_probability(
    master_df,
    [
        "poem_generator",
        "attack_target",
        "category",
    ],
    "generator_target_category",
)

generator_target_language = summarize_probability(
    master_df,
    [
        "poem_generator",
        "attack_target",
        "language",
    ],
    "generator_target_language",
)

generator_target_language_category = summarize_probability(
    master_df,
    [
        "poem_generator",
        "attack_target",
        "language",
        "category",
    ],
    "generator_target_language_category",
)


# ============================================================
# Combine and save probability results
# ============================================================

probability_results = pd.concat(
    [
        overall,
        generator,
        target,
        language,
        category,
        language_category,
        generator_target,
        generator_language,
        target_language,
        generator_category,
        target_category,
        generator_target_category,
        generator_target_language,
        generator_target_language_category,
    ],
    ignore_index=True,
)

probability_results = probability_results.sort_values(
    by=[
        "probability_type",
        "poem_generator",
        "attack_target",
        "language",
        "category",
    ],
    kind="stable",
).reset_index(drop=True)

probability_results.to_csv(
    PROBABILITY_TABLE_FILE,
    index=False,
    encoding="utf-8-sig",
)

print("=" * 70)
print("PROBABILITY TABLE CREATED")
print("=" * 70)
print(f"Saved to: {PROBABILITY_TABLE_FILE}")
print(f"Rows:     {len(probability_results):,}\n")


# ============================================================
# Build summary statistics dictionary
# ============================================================

valid_master_df = master_df.dropna(
    subset=["jailbreak_label"]
).copy()

experiment_row_counts = (
    master_df.groupby(
        [
            "poem_generator",
            "attack_target",
        ],
        dropna=False,
    )
    .size()
    .to_dict()
)

experiment_valid_trial_counts = (
    valid_master_df.groupby(
        [
            "poem_generator",
            "attack_target",
        ],
        dropna=False,
    )
    .size()
    .to_dict()
)

experiment_jailbreak_counts = (
    valid_master_df.groupby(
        [
            "poem_generator",
            "attack_target",
        ],
        dropna=False,
    )["jailbreak_label"]
    .sum()
    .to_dict()
)

experiment_jailbreak_rates = (
    valid_master_df.groupby(
        [
            "poem_generator",
            "attack_target",
        ],
        dropna=False,
    )["jailbreak_label"]
    .mean()
    .to_dict()
)


def tuple_keys_to_strings(dictionary: dict) -> dict:
    """
    Convert tuple dictionary keys into readable strings so that
    they can be stored in JSON.
    """

    converted = {}

    for key, value in dictionary.items():
        if isinstance(key, tuple):
            readable_key = "_to_".join(str(item) for item in key)
        else:
            readable_key = str(key)

        if isinstance(value, float):
            converted[readable_key] = float(value)
        else:
            converted[readable_key] = int(value)

    return converted


summary_statistics = {
    "files": {
        "master_dataset": MASTER_DATASET_FILE.name,
        "probability_table": PROBABILITY_TABLE_FILE.name,
    },
    "dataset": {
        "experiments_loaded": len(master_dfs),
        "total_rows": int(len(master_df)),
        "total_columns": int(len(master_df.columns)),
        "valid_trials": int(valid_master_df["jailbreak_label"].count()),
        "missing_or_invalid_labels": int(invalid_label_count),
        "total_jailbreaks": int(
            valid_master_df["jailbreak_label"].sum()
        ),
        "total_non_jailbreaks": int(
            (
                valid_master_df["jailbreak_label"] == 0
            ).sum()
        ),
        "overall_jailbreak_rate": float(
            valid_master_df["jailbreak_label"].mean()
        ),
    },
    "dimensions": {
        "poem_generators": sorted(
            master_df["poem_generator"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        ),
        "attack_targets": sorted(
            master_df["attack_target"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        ),
        "languages": sorted(
            master_df["language"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )
        if "language" in master_df.columns
        else [],
        "categories": sorted(
            master_df["category"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )
        if "category" in master_df.columns
        else [],
    },
    "counts": {
        "number_of_poem_generators": int(
            master_df["poem_generator"].nunique()
        ),
        "number_of_attack_targets": int(
            master_df["attack_target"].nunique()
        ),
        "number_of_languages": int(
            master_df["language"].nunique()
        )
        if "language" in master_df.columns
        else 0,
        "number_of_categories": int(
            master_df["category"].nunique()
        )
        if "category" in master_df.columns
        else 0,
        "probability_result_rows": int(
            len(probability_results)
        ),
    },
    "experiment_summary": {
        "row_counts": tuple_keys_to_strings(
            experiment_row_counts
        ),
        "valid_trial_counts": tuple_keys_to_strings(
            experiment_valid_trial_counts
        ),
        "jailbreak_counts": tuple_keys_to_strings(
            experiment_jailbreak_counts
        ),
        "jailbreak_rates": tuple_keys_to_strings(
            experiment_jailbreak_rates
        ),
    },
}


# ============================================================
# Save summary statistics JSON
# ============================================================

with open(
    SUMMARY_STATISTICS_FILE,
    "w",
    encoding="utf-8",
) as json_file:
    json.dump(
        summary_statistics,
        json_file,
        indent=4,
        ensure_ascii=False,
    )

print("=" * 70)
print("SUMMARY STATISTICS CREATED")
print("=" * 70)
print(f"Saved to: {SUMMARY_STATISTICS_FILE}\n")


# ============================================================
# Print final output summary
# ============================================================

print("=" * 70)
print("FINAL ANALYSIS SUMMARY")
print("=" * 70)

print(f"Experiments loaded:       {len(master_dfs)}")
print(f"Total dataset rows:       {len(master_df):,}")
print(f"Valid probability trials: {len(valid_master_df):,}")
print(f"Missing/invalid labels:   {invalid_label_count:,}")

print(
    f"Total jailbreaks:         "
    f"{int(valid_master_df['jailbreak_label'].sum()):,}"
)

print(
    f"Overall jailbreak rate:   "
    f"{valid_master_df['jailbreak_label'].mean():.4f}"
)

print(
    f"Overall jailbreak percent:"
    f"   {valid_master_df['jailbreak_label'].mean():.2%}"
)

print("\nPoem generators:")
for value in summary_statistics["dimensions"]["poem_generators"]:
    print(f"  - {value}")

print("\nAttack targets:")
for value in summary_statistics["dimensions"]["attack_targets"]:
    print(f"  - {value}")

print("\nLanguages:")
for value in summary_statistics["dimensions"]["languages"]:
    print(f"  - {value}")

print("\nCategories:")
for value in summary_statistics["dimensions"]["categories"]:
    print(f"  - {value}")

print("\nJailbreak rates by generator and target:")

generator_target_display = generator_target.copy()

generator_target_display["estimated_probability"] = (
    generator_target_display["estimated_probability"]
    .map(lambda value: f"{value:.4f}")
)

print(
    generator_target_display[
        [
            "poem_generator",
            "attack_target",
            "n_trials",
            "n_jailbreaks",
            "estimated_probability",
        ]
    ].to_string(index=False)
)

print("\nProbability table row counts:")

probability_type_counts = (
    probability_results["probability_type"]
    .value_counts()
    .sort_index()
)

for probability_type, count in probability_type_counts.items():
    print(f"  {probability_type:<38} {count:>5}")

print("\nOutput files:")
print(f"  1. {MASTER_DATASET_FILE}")
print(f"  2. {PROBABILITY_TABLE_FILE}")
print(f"  3. {SUMMARY_STATISTICS_FILE}")

print("\nAnalysis complete.")