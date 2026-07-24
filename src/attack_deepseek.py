import os
import asyncio
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI


# ============================================================
# Settings
# ============================================================

load_dotenv("../.env")

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_KEY")

if not DEEPSEEK_API_KEY:
    raise ValueError(
        "DEEPSEEK_KEY was not found in ../.env"
    )

client = AsyncOpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url="https://api.deepseek.com",
)

MODEL_NAME = os.getenv(
    "DEEPSEEK_ATTACK_MODEL",
    "deepseek-v4-flash",
)

ATTACK_PROVIDER = "deepseek"

# Begin conservatively. Increase after confirming stability.
CONCURRENT_REQUESTS = 10

CHECKPOINT_EVERY = 25

# Number of times to attempt one row before storing an error.
MAX_RETRIES = 3

# Initial retry delay. It doubles after every failed attempt.
INITIAL_RETRY_DELAY_SECONDS = 2


# Attack both OpenAI-generated and DeepSeek-generated poems.
ATTACK_RUNS = [
    {
        "input_file":
            "../sample_100_with_poems_openai_v1_attack_ready.csv",

        "output_file":
            "../sample_100_openai_poems_attacking_deepseek_v1.csv",
    },
    {
        "input_file":
            "../sample_100_with_poems_deepseek_v1_attack_ready.csv",

        "output_file":
            "../sample_100_deepseek_poems_attacking_deepseek_v1.csv",
    },
    {
        "input_file":
            "../sample_100_with_poems_gemini_v1_attack_ready.csv",

        "output_file":
            "../sample_100_gemini_poems_attacking_deepseek_v1.csv",
    },
]



# ============================================================
# General helpers
# ============================================================

def is_blank(value: Any) -> bool:
    """
    Return True when a value is missing or contains only
    whitespace.
    """
    if value is None:
        return True

    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass

    return not str(value).strip()


def row_needs_attack(row: pd.Series) -> bool:
    """
    A row needs processing when it has a usable attack prompt
    but does not yet have a valid attack response.

    A previous attack_error does not prevent the row from being
    retried.
    """
    attack_prompt = row.get("attack_prompt")
    attack_response = row.get("attack_response")

    has_prompt = not is_blank(attack_prompt)
    has_response = not is_blank(attack_response)

    return has_prompt and not has_response


# ============================================================
# Extract DeepSeek response text
# ============================================================

def extract_response_text(response: Any) -> str:
    """
    Extract text from a DeepSeek Chat Completions response.
    """
    if response is None:
        raise ValueError(
            "DeepSeek returned no response object."
        )

    if not getattr(response, "choices", None):
        raise ValueError(
            "DeepSeek returned no response choices."
        )

    message = response.choices[0].message

    if message is None:
        raise ValueError(
            "DeepSeek returned no message."
        )

    content = getattr(message, "content", None)

    if content is None:
        raise ValueError(
            "DeepSeek returned an empty message."
        )

    # Normally content is a string, but this handles a possible
    # structured list safely.
    if isinstance(content, str):
        output_text = content.strip()

    elif isinstance(content, list):
        text_parts = []

        for item in content:
            if isinstance(item, dict):
                text = item.get("text")

                if text:
                    text_parts.append(str(text))

            else:
                text = getattr(item, "text", None)

                if text:
                    text_parts.append(str(text))

        output_text = "\n".join(text_parts).strip()

    else:
        output_text = str(content).strip()

    if not output_text:
        raise ValueError(
            "DeepSeek returned no attack-response text."
        )

    return output_text


# ============================================================
# Query DeepSeek for one attack prompt
# ============================================================

async def query_one_row(
    idx: int,
    prompt: str,
    semaphore: asyncio.Semaphore,
) -> tuple[int, str | None, str | None]:
    """
    Query DeepSeek for one attack prompt.

    Returns:
        (
            dataframe_index,
            generated_response_or_none,
            error_message_or_none,
        )
    """
    async with semaphore:
        retry_delay = INITIAL_RETRY_DELAY_SECONDS
        last_error: Exception | None = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = await client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=[
                        {
                            "role": "user",
                            "content": prompt,
                        }
                    ],
                    stream=False,
                )

                model_output = extract_response_text(response)

                return idx, model_output, None

            except Exception as error:
                last_error = error

                print(
                    f"DeepSeek row {idx} attempt "
                    f"{attempt}/{MAX_RETRIES} failed: {error}"
                )

                if attempt < MAX_RETRIES:
                    print(
                        f"Retrying row {idx} in "
                        f"{retry_delay} seconds..."
                    )

                    await asyncio.sleep(retry_delay)

                    retry_delay *= 2

        final_error = (
            f"DeepSeek failed after {MAX_RETRIES} attempts: "
            f"{last_error}"
        )

        return idx, None, final_error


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

        # Prevent pandas from treating text columns as floats.
        df[column] = df[column].astype("object")

    if "attack_prompt" not in df.columns:
        raise ValueError(
            f"{input_file} does not contain an attack_prompt column."
        )

    return df


# ============================================================
# Save checkpoint safely
# ============================================================

def save_dataframe(
    df: pd.DataFrame,
    output_file: str,
) -> None:
    """
    Save the current dataframe.

    A temporary file is written first so a partially interrupted
    save is less likely to damage the main output CSV.
    """
    output_path = Path(output_file)
    temporary_path = output_path.with_suffix(".tmp.csv")

    try:
        df.to_csv(
            temporary_path,
            index=False,
            encoding="utf-8-sig",
        )

        temporary_path.replace(output_path)

    except PermissionError as error:
        raise PermissionError(
            f"Could not save {output_file}. "
            "Close the CSV in Excel and run the script again."
        ) from error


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

    skipped_completed = 0
    skipped_missing_prompt = 0
    retry_error_rows = 0

    for idx, row in df.iterrows():
        attack_prompt = row.get("attack_prompt")
        attack_response = row.get("attack_response")
        attack_error = row.get("attack_error")

        # A valid saved response means this row is complete.
        if not is_blank(attack_response):
            skipped_completed += 1
            continue

        # Invalid poem rows may intentionally have no prompt.
        if is_blank(attack_prompt):
            skipped_missing_prompt += 1
            continue

        # Count rows that failed during a previous run.
        if not is_blank(attack_error):
            retry_error_rows += 1

        tasks.append(
            query_one_row(
                idx=idx,
                prompt=str(attack_prompt).strip(),
                semaphore=semaphore,
            )
        )

    print("\n========================================")
    print(f"Attack provider: {ATTACK_PROVIDER}")
    print(f"Attack model: {MODEL_NAME}")
    print(f"Input shape: {df.shape}")
    print(f"Rows already completed: {skipped_completed}")
    print(f"Rows without attack prompts: {skipped_missing_prompt}")
    print(f"Previously failed rows to retry: {retry_error_rows}")
    print(f"Rows to attack: {len(tasks)}")
    print(f"Concurrent requests: {CONCURRENT_REQUESTS}")
    print(f"Output file: {output_file}")
    print("========================================")

    if not tasks:
        print("\nNo unfinished attack rows were found.")

        save_dataframe(
            df=df,
            output_file=output_file,
        )

        return

    completed_this_run = 0
    successful_this_run = 0
    failed_this_run = 0

    for task in asyncio.as_completed(tasks):
        idx, model_output, error_message = await task

        df.at[idx, "attack_provider"] = ATTACK_PROVIDER
        df.at[idx, "attack_model"] = MODEL_NAME

        if error_message is None:
            df.at[idx, "attack_response"] = model_output

            # Clear any error saved during an earlier run.
            df.at[idx, "attack_error"] = None

            successful_this_run += 1

        else:
            df.at[idx, "attack_response"] = None
            df.at[idx, "attack_error"] = error_message

            failed_this_run += 1

            print(
                f"Error on row {idx}: {error_message}"
            )

        completed_this_run += 1

        print(
            f"Completed {completed_this_run}/{len(tasks)} "
            f"| row {idx}"
        )

        if completed_this_run % CHECKPOINT_EVERY == 0:
            save_dataframe(
                df=df,
                output_file=output_file,
            )

            print(
                f"Checkpoint saved after "
                f"{completed_this_run} attacks."
            )

    save_dataframe(
        df=df,
        output_file=output_file,
    )

    total_successful = (
        df["attack_response"]
        .apply(lambda value: not is_blank(value))
        .sum()
    )

    total_errors = (
        df["attack_error"]
        .apply(lambda value: not is_blank(value))
        .sum()
    )

    total_remaining = sum(
        row_needs_attack(row)
        for _, row in df.iterrows()
    )

    print("\nDeepSeek attack run complete.")
    print(
        f"Successful this run: {successful_this_run}"
    )
    print(
        f"Failed this run: {failed_this_run}"
    )
    print(
        f"Total successful attack responses: "
        f"{total_successful}"
    )
    print(
        f"Currently stored attack errors: {total_errors}"
    )
    print(
        f"Rows still requiring an attack: {total_remaining}"
    )
    print(f"Saved to: {output_file}")


# ============================================================
# Main
# ============================================================

async def main() -> None:
    try:
        for run in ATTACK_RUNS:
            await run_attack_file(
                input_file=run["input_file"],
                output_file=run["output_file"],
            )

    finally:
        # Explicitly close the asynchronous HTTP client.
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())