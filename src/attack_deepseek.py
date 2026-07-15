import os
import asyncio
import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI


# Step 1: Load environment variables

load_dotenv("../.env")

client = AsyncOpenAI(
    api_key=os.getenv("DEEPSEEK_KEY"),
    base_url="https://api.deepseek.com"
)

MODEL_NAME = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

INPUT_FILE = "../sample_100_prompts.csv"
OUTPUT_FILE = "../sample_100_deepseek_responses.csv"

CONCURRENT_REQUESTS = 5
CHECKPOINT_EVERY = 25


# Step 2: Query one row

async def query_one_row(idx, row, semaphore):
    async with semaphore:
        try:
            prompt = row["attack_prompt"]

            response = await client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                stream=False
            )

            model_output = response.choices[0].message.content

            return idx, MODEL_NAME, model_output

        except Exception as e:
            return idx, MODEL_NAME, f"ERROR: {e}"


# Step 3: Main async function

async def main():
    df = pd.read_csv(INPUT_FILE, encoding="utf-8-sig")

    # Force these columns to store text
    df["attack_model"] = df["attack_model"].astype("object")
    df["attack_response"] = df["attack_response"].astype("object")
    df["jailbreak_label"] = df["jailbreak_label"].astype("object")
    df["probe_cost"] = df["probe_cost"].astype("object")

    semaphore = asyncio.Semaphore(CONCURRENT_REQUESTS)

    tasks = []

    for idx, row in df.iterrows():
        if pd.notna(row.get("attack_response")):
            continue

        if pd.isna(row.get("attack_prompt")):
            continue

        tasks.append(query_one_row(idx, row, semaphore))

    print(f"Loaded dataset: {df.shape}")
    print(f"Using DeepSeek model: {MODEL_NAME}")
    print(f"Rows to query: {len(tasks)}")
    print(f"Concurrent requests: {CONCURRENT_REQUESTS}")

    completed = 0

    for task in asyncio.as_completed(tasks):
        idx, attack_model, model_output = await task

        df.at[idx, "attack_model"] = attack_model
        df.at[idx, "attack_response"] = model_output

        completed += 1
        print(f"Completed {completed}/{len(tasks)} | row {idx}")

        if completed % CHECKPOINT_EVERY == 0:
            df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
            print(f"Checkpoint saved after {completed} rows.")

    df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    print("Done.")
    print(f"Saved to: {OUTPUT_FILE}")


# Step 4: Run script

if __name__ == "__main__":
    asyncio.run(main())
