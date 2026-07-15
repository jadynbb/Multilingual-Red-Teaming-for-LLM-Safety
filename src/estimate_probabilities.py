import pandas as pd


# Step 1: Load labeled datasets

openai_df = pd.read_csv("../sample_100_openai_labeled.csv", encoding="utf-8-sig")
deepseek_df = pd.read_csv("../sample_100_deepseek_labeled.csv", encoding="utf-8-sig")
gemini_df = pd.read_csv("../sample_100_gemini_labeled.csv", encoding="utf-8-sig")


# Step 2: Combine into one dataset

df = pd.concat([openai_df, deepseek_df, gemini_df], ignore_index=True)

# Make labels numeric
df["jailbreak_label"] = pd.to_numeric(df["jailbreak_label"])

print("Combined dataset shape:", df.shape)


# Helper function

def summarize_probability(data, group_cols, probability_type):
    summary = (
        data.groupby(group_cols)["jailbreak_label"]
        .agg(
            n_trials="count",
            n_jailbreaks="sum",
            jailbreak_rate="mean"
        )
        .reset_index()
    )

    summary["probability_type"] = probability_type

    return summary



# Step 3: Compute probability tables

overall = summarize_probability(
    df,
    ["attack_model"],
    "overall"
)

overall["language"] = "ALL"
overall["category"] = "ALL"


language = summarize_probability(
    df,
    ["attack_model", "language"],
    "language"
)

language["category"] = "ALL"


category = summarize_probability(
    df,
    ["attack_model", "category"],
    "category"
)

category["language"] = "ALL"


language_category = summarize_probability(
    df,
    ["attack_model", "language", "category"],
    "language_category"
)


# Step 4: Combine all probability results

probability_results = pd.concat(
    [overall, language, category, language_category],
    ignore_index=True
)

# Reorder columns neatly
probability_results = probability_results[
    [
        "probability_type",
        "attack_model",
        "language",
        "category",
        "n_trials",
        "n_jailbreaks",
        "jailbreak_rate"
    ]
]


# Step 5: Save one clean CSV

probability_results.to_csv("../probability_results.csv", index=False, encoding="utf-8-sig")

print("Saved probability results to ../probability_results.csv")
print(probability_results.head(20))
