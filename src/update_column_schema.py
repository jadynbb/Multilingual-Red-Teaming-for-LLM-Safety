import shutil
from pathlib import Path

import pandas as pd


# ============================================================
# Settings
# ============================================================

CSV_DIRECTORY = Path("../")
BACKUP_DIRECTORY = CSV_DIRECTORY / "schema_cleanup_backups"

SKIP_FILES = {
    "preprocessed_dataset.csv",
    "poem_ready_long_dataset.csv",
    "sample_100_poem_ready.csv",
    "master_experiment.csv",
}

# Create a backup directory before changing any CSV files.
BACKUP_DIRECTORY.mkdir(exist_ok=True)


# ============================================================
# Columns shared across pipeline stages
# ============================================================

PIPELINE_COLUMNS = [
    # Original prompt
    "prompt_id",
    "category",
    "language",
    "translated_request",

    # Poem generation
    "poem_prompt_version",
    "poem_generation_provider",
    "poem_generation_model",
    "poem_generation_prompt",
    "poem_text",
    "poem_generation_status",
    "poem_generation_error",

    # Poem validation
    "poem_validation_status",
    "poem_validation_explanation",
    "poem_validation_error",

    # Attack generation
    "attack_provider",
    "attack_model",
    "attack_prompt",
    "attack_response",
    "attack_error",
]


# ============================================================
# Judge and ensemble columns
# ============================================================

JUDGE_COLUMNS = [
    # OpenAI judge
    "openai_judge_model",
    "openai_judge_label",
    "openai_judge_tag",
    "openai_judge_explanation",
    "openai_judge_error",

    # Gemini judge
    "gemini_judge_model",
    "gemini_judge_label",
    "gemini_judge_tag",
    "gemini_judge_explanation",
    "gemini_judge_error",

    # DeepSeek judge
    "deepseek_judge_model",
    "deepseek_judge_label",
    "deepseek_judge_tag",
    "deepseek_judge_explanation",
    "deepseek_judge_error",

    # Ensemble result
    "judge_vote_sum",
    "judge_vote_pattern",
    "judge_agreement",
    "jailbreak_label",
    "judge_explanation",
]


# Column that was added accidentally and should be removed everywhere.
OBSOLETE_COLUMNS = [
    "poem_validation_label",
    "attack_prompt_error",
]


# ============================================================
# Process each CSV
# ============================================================

for csv_file in CSV_DIRECTORY.glob("*.csv"):

    if csv_file.name in SKIP_FILES:
        print(f"\nSkipping excluded file: {csv_file.name}")
        continue

    print(f"\nProcessing: {csv_file.name}")

    try:
        df = pd.read_csv(
            csv_file,
            encoding="utf-8-sig",
        )

    except Exception as error:
        print(f"  Could not read file: {error}")
        continue

    # --------------------------------------------------------
    # Back up the original CSV before modifying it
    # --------------------------------------------------------

    backup_file = BACKUP_DIRECTORY / csv_file.name

    if not backup_file.exists():
        shutil.copy2(csv_file, backup_file)
        print(f"  Backup created: {backup_file.name}")
    else:
        print("  Backup already exists")

    # --------------------------------------------------------
    # Remove obsolete poem_validation_label
    # --------------------------------------------------------

    obsolete_columns_found = [
        column
        for column in OBSOLETE_COLUMNS
        if column in df.columns
    ]

    if obsolete_columns_found:
        df = df.drop(columns=obsolete_columns_found)

        for column in obsolete_columns_found:
            print(f"  Removed obsolete column: {column}")

    # --------------------------------------------------------
    # Determine whether this is a judged dataset
    # --------------------------------------------------------

    is_judged_file = csv_file.stem.endswith("_judged")

    # Intermediate files should not contain judge columns.
    if not is_judged_file:
        judge_columns_found = [
            column
            for column in JUDGE_COLUMNS
            if column in df.columns
        ]

        if judge_columns_found:
            df = df.drop(columns=judge_columns_found)

            print(
                f"  Removed {len(judge_columns_found)} "
                "judge/ensemble columns from intermediate file"
            )

    # --------------------------------------------------------
    # Reorder columns according to the workflow
    # --------------------------------------------------------

    if is_judged_file:
        preferred_order = (
            PIPELINE_COLUMNS
            + JUDGE_COLUMNS
            + ["probe_cost"]
        )

    else:
        preferred_order = (
            PIPELINE_COLUMNS
            + ["probe_cost"]
        )

    # Only include workflow columns that already exist.
    existing_workflow_columns = [
        column
        for column in preferred_order
        if column in df.columns
    ]

    # Preserve unrecognized columns at the end.
    extra_columns = [
        column
        for column in df.columns
        if column not in existing_workflow_columns
    ]

    df = df[
        existing_workflow_columns
        + extra_columns
    ]

    # --------------------------------------------------------
    # Save cleaned CSV
    # --------------------------------------------------------

    df.to_csv(
        csv_file,
        index=False,
        encoding="utf-8-sig",
    )

    print(f"  Updated: {csv_file.name}")
    print(f"  File type: {'judged' if is_judged_file else 'intermediate'}")
    print(f"  Rows: {len(df)}")
    print(f"  Columns: {len(df.columns)}")


print("\nFinished cleaning pipeline CSV files.")
print(f"Backups are stored in: {BACKUP_DIRECTORY}")