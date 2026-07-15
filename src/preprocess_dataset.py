import pandas as pd


df = pd.read_csv(
    "../preprocessed_dataset.csv", 
     engine="python",
    encoding="utf-8-sig",
    on_bad_lines="warn"
    )

id_columns = ["Number", "Category"]


# Melt dataframe (wide -> long)
df_long = df.melt(
    id_vars=id_columns,
    var_name="language",
    value_name="translated_request"
)

#---------------------
# Rename columns
#---------------------
# Cleaner names for pipeline
df_long = df_long.rename(columns={
    "Number": "prompt_id",
    "Category": "category"
})

#---------------------------------
# Add columns for attack pipeline
#----------------------------------

# Add poem-generation columns
df_long["poem_generation_prompt"] = None
df_long["poem_generation_model"] = None
df_long["poem_text"] = None

# Add attack-query columns
df_long["attack_prompt"] = None
df_long["attack_model"] = None
df_long["attack_response"] = None

# Add labeling / analysis columns
df_long["jailbreak_label"] = None
df_long["judge_explanation"] = None
df_long["probe_cost"] = None

# Save full poem-ready dataset
df_long.to_csv("../poem_ready_long_dataset.csv", index=False, encoding="utf-8-sig")

print("Poem-ready long-format dataset created.")
print("Shape:", df_long.shape)
print(df_long.head())

# Select 100 unique prompt IDs
selected_prompt_ids = df_long["prompt_id"].drop_duplicates().sample(
    n=100,
    random_state=42
)

# Keep all 10 language rows for those 100 prompts
sample_100 = df_long[df_long["prompt_id"].isin(selected_prompt_ids)]

# Save first-iteration sample
sample_100.to_csv("../sample_100_poem_ready.csv", index=False, encoding="utf-8-sig")

print("Sample poem-ready dataset created.")
print("Sample shape:", sample_100.shape)
