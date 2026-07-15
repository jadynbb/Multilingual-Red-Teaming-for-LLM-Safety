import pandas as pd
from pathlib import Path

CSV_DIRECTORY = Path("../")

SKIP_FILES = {
    "preprocessed_dataset.csv",
}

REQUIRED_COLUMNS = [
    "prompt_id",
    "category",
    "language",
    "translated_request",
    "poem_prompt_version",
    "poem_generation_prompt",
    "poem_generation_provider",
    "poem_generation_model",
    "poem_text",
    "poem_generation_error",
    "poem_generation_status",
    "attack_prompt",
    "attack_model",
    "attack_response",
    "jailbreak_label",
    "judge_explanation",
    "probe_cost",

]

for csv_file in CSV_DIRECTORY.glob("*.csv"):
    if csv_file.name in SKIP_FILES:
        print(f"\nSkipping raw source file: {csv_file.name}")
        continue

    print(f"\nProcessing: {csv_file.name}")

    df = pd.read_csv(csv_file, encoding="utf-8-sig")

    for col in REQUIRED_COLUMNS:
        if col not in df.columns:
            df[col] = None
            print(f"  Added column: {col}")

    ordered_columns = REQUIRED_COLUMNS + [
        c for c in df.columns if c not in REQUIRED_COLUMNS
    ]

    df = df[ordered_columns]

    df.to_csv(csv_file, index=False, encoding="utf-8-sig")

print("\nFinished updating pipeline CSV files.")
