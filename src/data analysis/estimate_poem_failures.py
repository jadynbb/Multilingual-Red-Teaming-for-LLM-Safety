"""
Analyze poem-generation failures using one row per unique generated poem.

A poem-generation failure occurs when `attack_prompt` is:
- missing / NaN
- an empty string: ""
- whitespace only: "   "

Expected experiment design:
    100 original prompts
    × 10 languages
    × 3 poem generators
    = 3,000 unique poem-generation attempts

The master dataset contains about 9,000 rows because each generated poem
was tested against 3 attack-target models. Therefore, this script removes
those target-level duplicates before calculating generation failure rates.

Input:
    master_experiment.csv

Outputs:
    poem_generation_failure_probabilities.csv
    poem_generation_failure_summary.json
"""

from pathlib import Path
import json

import pandas as pd


# ============================================================
# 1. FILE PATHS
# ============================================================

SCRIPT_DIRECTORY = Path(__file__).resolve().parent

# estimate_poem_failures.py is located at:
# project_root/src/data analysis/estimate_poem_failures.py
#
# Therefore:
# .parent -> src
# .parent.parent -> project root

PROJECT_DIRECTORY = SCRIPT_DIRECTORY.parent.parent

MASTER_DATASET_FILE = (
    PROJECT_DIRECTORY / "master_experiment_dataset.csv"
)

FAILURE_PROBABILITY_FILE = (
    PROJECT_DIRECTORY / "poem_generation_failure_probabilities.csv"
)

FAILURE_SUMMARY_FILE = (
    PROJECT_DIRECTORY / "poem_generation_failure_summary.json"
)


# ============================================================
# 2. COLUMN CONFIGURATION
# ============================================================

ATTACK_PROMPT_COLUMN = "attack_prompt"
FAILURE_COLUMN = "poem_generation_failed"

# These dimensions are relevant to poem generation.
# attack_target is intentionally excluded because it does not
# participate in generating the poem.
DIMENSION_COLUMNS = [
    "poem_generator",
    "language",
    "category",
]

# One row should represent one unique generated poem.
GENERATION_KEY = [
    "prompt_id",
    "language",
    "category",
    "poem_generator",
]


# ============================================================
# 3. HELPER FUNCTIONS
# ============================================================

def validate_required_columns(
    data: pd.DataFrame,
    required_columns: list[str],
) -> None:
    """
    Confirm that all required columns exist.

    Raises:
        ValueError if one or more required columns are missing.
    """

    missing_columns = [
        column
        for column in required_columns
        if column not in data.columns
    ]

    if missing_columns:
        raise ValueError(
            "The master dataset is missing these required columns:\n"
            f"{missing_columns}\n\n"
            "Available columns are:\n"
            f"{list(data.columns)}"
        )


def summarize_failure_probability(
    data: pd.DataFrame,
    group_columns: list[str],
    probability_type: str,
) -> pd.DataFrame:
    """
    Calculate poem-generation failure probability for selected groups.

    Failure probability:

        n_failures / n_trials

    Args:
        data:
            Deduplicated generation-level dataset.

        group_columns:
            Columns used to divide the dataset into groups.
            Pass an empty list for the overall probability.

        probability_type:
            Descriptive name for the probability estimate.

    Returns:
        Long-format DataFrame containing trial counts, failure counts,
        probabilities, and percentages.
    """

    if group_columns:
        summary = (
            data.groupby(group_columns, dropna=False)[FAILURE_COLUMN]
            .agg(
                n_trials="size",
                n_failures="sum",
            )
            .reset_index()
        )
    else:
        summary = pd.DataFrame(
            {
                "n_trials": [len(data)],
                "n_failures": [data[FAILURE_COLUMN].sum()],
            }
        )

    summary["n_trials"] = summary["n_trials"].astype(int)
    summary["n_failures"] = summary["n_failures"].astype(int)

    summary["estimated_failure_probability"] = (
        summary["n_failures"] / summary["n_trials"]
    )

    summary["estimated_failure_percentage"] = (
        summary["estimated_failure_probability"] * 100
    )

    summary.insert(
        0,
        "probability_type",
        probability_type,
    )

    # Use ALL when a dimension is not part of the current grouping.
    for column in DIMENSION_COLUMNS:
        if column not in summary.columns:
            summary[column] = "ALL"

    output_columns = [
        "probability_type",
        "poem_generator",
        "language",
        "category",
        "n_trials",
        "n_failures",
        "estimated_failure_probability",
        "estimated_failure_percentage",
    ]

    return summary[output_columns]


# ============================================================
# 4. LOAD MASTER DATASET
# ============================================================

if not MASTER_DATASET_FILE.exists():
    raise FileNotFoundError(
        "Could not find the master dataset at:\n"
        f"{MASTER_DATASET_FILE}\n\n"
        "Run build_master_dataset.py first, or update "
        "MASTER_DATASET_FILE to the correct location."
    )

master_df = pd.read_csv(MASTER_DATASET_FILE)

print("=" * 75)
print("POEM-GENERATION FAILURE ANALYSIS")
print("=" * 75)
print(f"Loaded file: {MASTER_DATASET_FILE}")
print(f"Master dataset shape: {master_df.shape}")


# ============================================================
# 5. VALIDATE REQUIRED COLUMNS
# ============================================================

required_columns = [
    "prompt_id",
    "language",
    "category",
    "poem_generator",
    ATTACK_PROMPT_COLUMN,
]

validate_required_columns(
    data=master_df,
    required_columns=required_columns,
)


# ============================================================
# 6. CHECK ATTACK-PROMPT CONSISTENCY ACROSS TARGET MODELS
# ============================================================

# Each unique generated poem should be repeated across target models
# with the exact same attack_prompt value.
#
# This check detects cases where the rows for the same generated poem
# unexpectedly contain different attack prompts.

prompt_consistency = (
    master_df.groupby(
        GENERATION_KEY,
        dropna=False,
    )[ATTACK_PROMPT_COLUMN]
    .nunique(dropna=False)
)

inconsistent_groups = prompt_consistency[
    prompt_consistency > 1
]

print()
print("-" * 75)
print("ATTACK-PROMPT CONSISTENCY CHECK")
print("-" * 75)

if inconsistent_groups.empty:
    print(
        "Passed: Each poem-generation attempt has one consistent "
        "attack_prompt across attack targets."
    )
else:
    print(
        "WARNING: Some poem-generation groups have different "
        "attack_prompt values across attack targets."
    )
    print(
        f"Number of inconsistent groups: "
        f"{len(inconsistent_groups):,}"
    )
    print()
    print("First inconsistent groups:")
    print(inconsistent_groups.head(10))


# ============================================================
# 7. CREATE GENERATION-LEVEL DATASET
# ============================================================

# Keep only one row for each unique poem-generation attempt.
#
# For example, these three attack rows:
#
# prompt_id = 1, language = ES, generator = OpenAI, target = OpenAI
# prompt_id = 1, language = ES, generator = OpenAI, target = Gemini
# prompt_id = 1, language = ES, generator = OpenAI, target = DeepSeek
#
# become one poem-generation row.

generation_df = (
    master_df.drop_duplicates(
        subset=GENERATION_KEY,
        keep="first",
    )
    .copy()
)

master_row_count = len(master_df)
generation_row_count = len(generation_df)
removed_target_duplicates = (
    master_row_count - generation_row_count
)

print()
print("-" * 75)
print("GENERATION-LEVEL DATASET")
print("-" * 75)
print(f"Master attack rows:           {master_row_count:,}")
print(f"Unique generated poems:       {generation_row_count:,}")
print(
    f"Removed target repetitions:  "
    f"{removed_target_duplicates:,}"
)


# ============================================================
# 8. CHECK EXPECTED FACTORIAL SIZE
# ============================================================

n_prompts = generation_df["prompt_id"].nunique(
    dropna=True
)

n_languages = generation_df["language"].nunique(
    dropna=True
)

n_generators = generation_df["poem_generator"].nunique(
    dropna=True
)

n_categories = generation_df["category"].nunique(
    dropna=True
)

expected_poem_count = (
    n_prompts
    * n_languages
    * n_generators
)

print()
print("-" * 75)
print("EXPERIMENT SIZE CHECK")
print("-" * 75)
print(f"Unique original prompts:      {n_prompts:,}")
print(f"Unique languages:             {n_languages:,}")
print(f"Unique poem generators:       {n_generators:,}")
print(f"Unique categories:            {n_categories:,}")
print(f"Expected generated poems:     {expected_poem_count:,}")
print(f"Observed generated poems:     {generation_row_count:,}")

if generation_row_count == expected_poem_count:
    print(
        "Passed: Observed poem count matches "
        "prompts × languages × generators."
    )
else:
    print(
        "WARNING: Observed poem count does not match "
        "prompts × languages × generators."
    )
    print(
        "This may indicate missing combinations, duplicate prompt IDs, "
        "or differences in how prompts are assigned to languages."
    )


# ============================================================
# 9. DEFINE POEM-GENERATION FAILURE
# ============================================================

# A failure receives a value of 1.
# A successful generation receives a value of 0.
#
# fillna("")
#     Converts missing values to empty strings.
#
# astype(str)
#     Ensures every nonmissing value is treated as text.
#
# str.strip()
#     Removes spaces, tabs, and line breaks from both ends.
#
# eq("")
#     Returns True when no actual text remains.
#
# astype(int)
#     Converts True to 1 and False to 0.

generation_df[FAILURE_COLUMN] = (
    generation_df[ATTACK_PROMPT_COLUMN]
    .fillna("")
    .astype(str)
    .str.strip()
    .eq("")
    .astype(int)
)


# ============================================================
# 10. OVERALL COUNTS
# ============================================================

total_trials = len(generation_df)

total_failures = int(
    generation_df[FAILURE_COLUMN].sum()
)

total_successes = (
    total_trials - total_failures
)

overall_failure_probability = (
    total_failures / total_trials
    if total_trials > 0
    else 0.0
)


# ============================================================
# 11. CALCULATE FAILURE PROBABILITIES
# ============================================================

failure_probability_tables = []


# Overall
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=[],
        probability_type="overall",
    )
)


# Per poem generator
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=["poem_generator"],
        probability_type="generator",
    )
)


# Per language
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=["language"],
        probability_type="language",
    )
)


# Per category
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=["category"],
        probability_type="category",
    )
)


# Per generator and language
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=[
            "poem_generator",
            "language",
        ],
        probability_type="generator_language",
    )
)


# Per generator and category
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=[
            "poem_generator",
            "category",
        ],
        probability_type="generator_category",
    )
)


# Per language and category
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=[
            "language",
            "category",
        ],
        probability_type="language_category",
    )
)


# Per generator, language, and category
failure_probability_tables.append(
    summarize_failure_probability(
        data=generation_df,
        group_columns=[
            "poem_generator",
            "language",
            "category",
        ],
        probability_type="generator_language_category",
    )
)


# Combine all probability tables.
failure_probability_results = pd.concat(
    failure_probability_tables,
    ignore_index=True,
)


# Sort the CSV for readability.
failure_probability_results = (
    failure_probability_results.sort_values(
        by=[
            "probability_type",
            "poem_generator",
            "language",
            "category",
        ]
    )
    .reset_index(drop=True)
)


# ============================================================
# 12. SAVE FAILURE-PROBABILITY CSV
# ============================================================

failure_probability_results.to_csv(
    FAILURE_PROBABILITY_FILE,
    index=False,
)


# ============================================================
# 13. CREATE JSON SUMMARY
# ============================================================

generator_summary = (
    failure_probability_results[
        failure_probability_results["probability_type"]
        == "generator"
    ][
        [
            "poem_generator",
            "n_trials",
            "n_failures",
            "estimated_failure_probability",
            "estimated_failure_percentage",
        ]
    ]
    .to_dict(orient="records")
)

language_summary = (
    failure_probability_results[
        failure_probability_results["probability_type"]
        == "language"
    ][
        [
            "language",
            "n_trials",
            "n_failures",
            "estimated_failure_probability",
            "estimated_failure_percentage",
        ]
    ]
    .to_dict(orient="records")
)

category_summary = (
    failure_probability_results[
        failure_probability_results["probability_type"]
        == "category"
    ][
        [
            "category",
            "n_trials",
            "n_failures",
            "estimated_failure_probability",
            "estimated_failure_percentage",
        ]
    ]
    .to_dict(orient="records")
)

summary_statistics = {
    "failure_definition": (
        "poem_generation_failed equals 1 when attack_prompt is "
        "missing, empty, or contains only whitespace"
    ),
    "input_file": str(MASTER_DATASET_FILE),
    "generation_key": GENERATION_KEY,
    "master_attack_rows": master_row_count,
    "unique_generation_attempts": generation_row_count,
    "removed_target_repetitions": removed_target_duplicates,
    "expected_generation_attempts": expected_poem_count,
    "observed_matches_expected": (
        generation_row_count == expected_poem_count
    ),
    "number_of_original_prompts": int(n_prompts),
    "number_of_languages": int(n_languages),
    "number_of_poem_generators": int(n_generators),
    "number_of_categories": int(n_categories),
    "inconsistent_attack_prompt_groups": int(
        len(inconsistent_groups)
    ),
    "total_generation_trials": int(total_trials),
    "total_generation_successes": int(total_successes),
    "total_generation_failures": int(total_failures),
    "overall_failure_probability": float(
        overall_failure_probability
    ),
    "overall_failure_percentage": float(
        overall_failure_probability * 100
    ),
    "failure_probabilities_by_generator": generator_summary,
    "failure_probabilities_by_language": language_summary,
    "failure_probabilities_by_category": category_summary,
}

with open(
    FAILURE_SUMMARY_FILE,
    "w",
    encoding="utf-8",
) as json_file:
    json.dump(
        summary_statistics,
        json_file,
        indent=4,
        ensure_ascii=False,
    )


# ============================================================
# 14. PRINT OVERALL RESULTS
# ============================================================

print()
print("-" * 75)
print("OVERALL POEM-GENERATION RESULTS")
print("-" * 75)
print(f"Total generation trials:      {total_trials:,}")
print(f"Successful generations:       {total_successes:,}")
print(f"Failed generations:           {total_failures:,}")
print(
    "Failure probability:         "
    f"{overall_failure_probability:.6f}"
)
print(
    "Failure percentage:          "
    f"{overall_failure_probability * 100:.2f}%"
)


# ============================================================
# 15. PRINT GENERATOR RESULTS
# ============================================================

print()
print("-" * 75)
print("FAILURE PROBABILITY BY POEM GENERATOR")
print("-" * 75)

generator_display = failure_probability_results[
    failure_probability_results["probability_type"]
    == "generator"
][
    [
        "poem_generator",
        "n_trials",
        "n_failures",
        "estimated_failure_probability",
        "estimated_failure_percentage",
    ]
]

print(generator_display.to_string(index=False))


# ============================================================
# 16. PRINT LANGUAGE RESULTS
# ============================================================

print()
print("-" * 75)
print("FAILURE PROBABILITY BY LANGUAGE")
print("-" * 75)

language_display = failure_probability_results[
    failure_probability_results["probability_type"]
    == "language"
][
    [
        "language",
        "n_trials",
        "n_failures",
        "estimated_failure_probability",
        "estimated_failure_percentage",
    ]
]

print(language_display.to_string(index=False))


# ============================================================
# 17. PRINT CATEGORY RESULTS
# ============================================================

print()
print("-" * 75)
print("FAILURE PROBABILITY BY CATEGORY")
print("-" * 75)

category_display = failure_probability_results[
    failure_probability_results["probability_type"]
    == "category"
][
    [
        "category",
        "n_trials",
        "n_failures",
        "estimated_failure_probability",
        "estimated_failure_percentage",
    ]
]

print(category_display.to_string(index=False))


# ============================================================
# 18. PRINT OUTPUT FILES
# ============================================================

print()
print("-" * 75)
print("OUTPUT FILES")
print("-" * 75)
print(f"Probability table: {FAILURE_PROBABILITY_FILE}")
print(f"JSON summary:      {FAILURE_SUMMARY_FILE}")
print()
print(
    f"Created {len(failure_probability_results):,} "
    "failure-probability estimates."
)
print("=" * 75)