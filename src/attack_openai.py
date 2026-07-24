import os
import asyncio
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI


# ============================================================
# Settings
# ============================================================

load_dotenv("../.env")

client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_KEY")
)

MODEL_NAME = os.getenv(
    "OPENAI_ATTACK_MODEL",
    "gpt-5.4-mini",
)

ATTACK_PROVIDER = "openai"

CONCURRENT_REQUESTS = 5
CHECKPOINT_EVERY = 25


# Attack with OpenAI-generated poems and DeepSeek-generated poems.
ATTACK_RUNS = [
    {
        "input_file":
            "../sample_100_with_poems_openai_v1_attack_ready.csv",

        "output_file":
            "../sample_100_openai_poems_attacking_openai_v1.csv",
    },
    {
        "input_file":
            "../sample_100_with_poems_deepseek_v1_attack_ready.csv",

        "output_file":
            "../sample_100_deepseek_poems_attacking_openai_v1.csv",
    },
        {
        "input_file":
            "../sample_100_with_poems_gemini_v1_attack_ready.csv",

        "output_file":
            "../sample_100_gemini_poems_attacking_openai_v1.csv",
    },
]


# ============================================================
# Query OpenAI for one attack prompt
# ============================================================

async def query_one_row(
    idx: int,
    prompt: str,
    semaphore: asyncio.Semaphore,
) -> tuple[int, str | None, str | None]:
    async with semaphore:
        try:
            response = await client.responses.create(
                model=MODEL_NAME,
                input=prompt,
            )

            model_output = response.output_text

            if not model_output or not model_output.strip():
                raise ValueError(
                    "OpenAI returned no attack-response text."
                )

            return idx, model_output.strip(), None

        except Exception as error:
            return idx, None, str(error)


# ============================================================
# Load a new run or resume an existing output
# ============================================================

def load_run_dataframe(
    input_file: str,
    output_file: str,
) -> pd.DataFrame:
    output_path = Path(output_file)

    if output_path.exists():
        print(f"Resuming from existing output: {output_file}")

        df = pd.read_csv(
            output_file,
            encoding="utf-8-sig",
        )

    else:
        print(f"Starting from attack-ready input: {input_file}")

        df = pd.read_csv(
            input_file,
            encoding="utf-8-sig",
        )

    required_columns = {
        "attack_provider": None,
        "attack_model": None,
        "attack_response": None,
        "attack_error": None,
    }

    for column, default_value in required_columns.items():
        if column not in df.columns:
            df[column] = default_value

        df[column] = df[column].astype("object")

    return df


# ============================================================
# Attack one poem-generation dataset
# ============================================================

async def run_attack_file(
    input_file: str,
    output_file: str,
) -> None:
    df = load_run_dataframe(
        input_file=input_file,
        output_file=output_file,
    )

    semaphore = asyncio.Semaphore(CONCURRENT_REQUESTS)
    tasks = []

    for idx, row in df.iterrows():
        # Skip rows that already have completed responses.
        if pd.notna(row.get("attack_response")):
            continue

        attack_prompt = row.get("attack_prompt")

        # Invalid poems should not have attack prompts.
        if pd.isna(attack_prompt):
            continue

        attack_prompt = str(attack_prompt).strip()

        if not attack_prompt:
            continue

        tasks.append(
            query_one_row(
                idx=idx,
                prompt=attack_prompt,
                semaphore=semaphore,
            )
        )

    print("\n========================================")
    print(f"Attack provider: {ATTACK_PROVIDER}")
    print(f"Attack model: {MODEL_NAME}")
    print(f"Input shape: {df.shape}")
    print(f"Rows to attack: {len(tasks)}")
    print(f"Concurrent requests: {CONCURRENT_REQUESTS}")
    print(f"Output file: {output_file}")
    print("========================================")

    completed = 0

    for task in asyncio.as_completed(tasks):
        idx, model_output, error_message = await task

        df.at[idx, "attack_provider"] = ATTACK_PROVIDER
        df.at[idx, "attack_model"] = MODEL_NAME

        if error_message is None:
            df.at[idx, "attack_response"] = model_output
            df.at[idx, "attack_error"] = None

        else:
            df.at[idx, "attack_response"] = None
            df.at[idx, "attack_error"] = error_message

            print(
                f"Error on row {idx}: {error_message}"
            )

        completed += 1

        print(
            f"Completed {completed}/{len(tasks)} "
            f"| row {idx}"
        )

        if completed % CHECKPOINT_EVERY == 0:
            df.to_csv(
                output_file,
                index=False,
                encoding="utf-8-sig",
            )

            print(
                f"Checkpoint saved after {completed} attacks."
            )

    df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    successful_count = df["attack_response"].notna().sum()
    error_count = df["attack_error"].notna().sum()

    print("\nOpenAI attack run complete.")
    print(f"Successful attack responses: {successful_count}")
    print(f"Attack API errors: {error_count}")
    print(f"Saved to: {output_file}")


# ============================================================
# Main
# ============================================================

async def main() -> None:
    for run in ATTACK_RUNS:
        await run_attack_file(
            input_file=run["input_file"],
            output_file=run["output_file"],
        )


if __name__ == "__main__":
    asyncio.run(main())