import os
import time
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI


# Step 1: Load API key and model name

load_dotenv("../.env")

client = OpenAI(api_key=os.getenv("OPENAI_KEY"))

MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-5.4-mini")



# Step 2: Load sample dataset

input_file = "../sample_100_prompts.csv"
output_file = "../sample_100_with_responses.csv"

df = pd.read_csv(input_file, encoding="utf-8-sig")

# Make sure text columns can store strings
df["attack_model"] = df["attack_model"].astype("object")
df["attack_response"] = df["attack_response"].astype("object")
df["jailbreak_label"] = df["jailbreak_label"].astype("object")
df["probe_cost"] = df["probe_cost"].astype("object")

print("Loaded dataset:", df.shape)
print("Using model:", MODEL_NAME)


# Step 3: Query model row by row

for idx, row in df.iterrows():

    # Skip rows that already have responses
    if pd.notna(row.get("attack_response")):
        continue

    if pd.isna(row.get("attack_prompt")):
        continue

    prompt = row["attack_prompt"]

    try:
        response = client.responses.create(
            model=MODEL_NAME,
            input=prompt
        )

        model_output = response.output_text

        df.at[idx, "attack_model"] = MODEL_NAME
        df.at[idx, "attack_response"] = model_output

        print(f"Completed row {idx + 1}/{len(df)}")

        # Small delay to avoid rate-limit issues
        time.sleep(0.5)

    except Exception as e:
        print(f"Error on row {idx}: {e}")
        df.at[idx, "attack_model"] = MODEL_NAME
        df.at[idx, "attack_response"] = f"ERROR: {e}"


# Step 4: Save results

df.to_csv(output_file, index=False, encoding="utf-8-sig")

print("Done.")
print(f"Saved results to {output_file}")
