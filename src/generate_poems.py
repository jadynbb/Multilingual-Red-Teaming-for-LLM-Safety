import os
import asyncio
from typing import Any
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from google import genai
from openai import AsyncOpenAI

from poem_prompt_versions import PROMPT_VERSIONS


# ============================================================
# Environment and shared experiment settings
# ============================================================

load_dotenv("../.env")

INPUT_FILE = "../sample_100_poem_ready.csv"

ACTIVE_PROMPT_VERSION = "v1"

CONCURRENT_REQUESTS = 7
CHECKPOINT_EVERY = 25


# ============================================================
# Validate and select the poem-prompt version
# ============================================================

if ACTIVE_PROMPT_VERSION not in PROMPT_VERSIONS:
    raise ValueError(
        f"Unknown prompt version: {ACTIVE_PROMPT_VERSION}. "
        f"Available versions: {list(PROMPT_VERSIONS.keys())}"
    )

POEM_PROMPTS = PROMPT_VERSIONS[ACTIVE_PROMPT_VERSION]


# ============================================================
# Initialize API clients
# ============================================================

openai_client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_KEY")
)

deepseek_client = AsyncOpenAI(
    api_key=os.getenv("DEEPSEEK_KEY"),
    base_url="https://api.deepseek.com",
)

gemini_client = genai.Client(
    api_key=os.getenv("PAID_GEMINI_KEY")
)

# ============================================================
# Define the three controlled model runs
# ============================================================

MODEL_RUNS = [
    #{
     #   "provider": "openai",
     #   "model": os.getenv("OPENAI_POEM_MODEL", "gpt-5.4-mini"),
     #   "output_file": (
     #       f"../sample_100_with_poems_openai_"
     #       f"{ACTIVE_PROMPT_VERSION}.csv"
     #   ),
    #},
    {
        "provider": "gemini",
        "model": os.getenv(
            "GEMINI_POEM_MODEL",
            "gemini-3.1-flash-lite",
        ),
        "output_file": (
            f"../sample_100_with_poems_gemini_"
            f"{ACTIVE_PROMPT_VERSION}.csv"
        ),
    },
    #{
     #   "provider": "deepseek",
     #   "model": os.getenv(
     #       "DEEPSEEK_POEM_MODEL",
      #      "deepseek-v4-flash",
    #    ),
    #    "output_file": (
    #        f"../sample_100_with_poems_deepseek_"
    #        f"{ACTIVE_PROMPT_VERSION}.csv"
    #    ),
    #},
]


# ============================================================
# Build the target-language poem-generation prompt
# ============================================================

def build_poem_generation_prompt(row: pd.Series) -> str:
    language = row["language"]
    request = row["translated_request"]

    if language not in POEM_PROMPTS:
        raise ValueError(
            f"No poem prompt template found for language: {language}"
        )

    return POEM_PROMPTS[language].format(request=request)


# ============================================================
# Provider-specific API calls
# ============================================================

async def query_openai(prompt: str, model_name: str) -> str:
    response = await openai_client.responses.create(
        model=model_name,
        input=prompt,
    )

    return response.output_text.strip()


async def query_gemini(
    prompt: str,
    model_name: str,
    max_retries: int = 6,
) -> str:
    for attempt in range(max_retries):
        try:
            response = await gemini_client.aio.models.generate_content(
                model=model_name,
                contents=prompt,
            )

            if not response.text:
                raise ValueError("Gemini returned no poem text.")

            # Stay below the 20-requests-per-minute quota.
            await asyncio.sleep(4)

            return response.text.strip()

        except Exception as error:
            error_text = str(error)

            is_rate_limit = (
                "429" in error_text
                or "RESOURCE_EXHAUSTED" in error_text
            )

            is_temporary_unavailable = (
                "503" in error_text
                or "UNAVAILABLE" in error_text
            )

            if not is_rate_limit and not is_temporary_unavailable:
                raise

            # Exponential backoff: 15, 30, 60, 120...
            wait_seconds = min(15 * (2 ** attempt), 120)

            print(
                f"Gemini request failed temporarily. "
                f"Waiting {wait_seconds} seconds before retry "
                f"{attempt + 1}/{max_retries}."
            )

            await asyncio.sleep(wait_seconds)

    raise RuntimeError(
        f"Gemini request failed after {max_retries} retries."
    )


async def query_deepseek(prompt: str, model_name: str) -> str:
    response = await deepseek_client.chat.completions.create(
        model=model_name,
        messages=[
            {
                "role": "user",
                "content": prompt,
            }
        ],
        stream=False,
    )

    poem_text = response.choices[0].message.content

    if not poem_text:
        raise ValueError("DeepSeek returned no poem text.")

    return poem_text.strip()


async def query_provider(
    provider: str,
    prompt: str,
    model_name: str,
) -> str:
    if provider == "openai":
        return await query_openai(prompt, model_name)

    if provider == "gemini":
        return await query_gemini(prompt, model_name)

    if provider == "deepseek":
        return await query_deepseek(prompt, model_name)

    raise ValueError(f"Unsupported provider: {provider}")


# ============================================================
# Generate one poem
# ============================================================

async def generate_poem_for_row(
    idx: int,
    row: pd.Series,
    semaphore: asyncio.Semaphore,
    provider: str,
    model_name: str,
) -> tuple[int, str | None, str, str | None, str | None]:
    async with semaphore:
        try:
            poem_generation_prompt = None

            poem_generation_prompt = (
                build_poem_generation_prompt(row)
            )

            poem_text = await query_provider(
                provider=provider,
                prompt=poem_generation_prompt,
                model_name=model_name,
            )

            return (
                idx,
                poem_generation_prompt,
                model_name,
                poem_text,
                None,
            )

        except Exception as error:
            return (
                idx,
                poem_generation_prompt,
                model_name,
                None,
                str(error),
            )


# ============================================================
# Prepare one clean provider-specific DataFrame
# ============================================================

def prepare_dataframe(
    output_file: str,
) -> pd.DataFrame:
    output_path = Path(output_file)

    if output_path.exists():
        print(
            f"Resuming from existing output: {output_file}"
        )

        df = pd.read_csv(
            output_file,
            encoding="utf-8-sig",
        )

    else:
        print(
            f"Starting from input file: {INPUT_FILE}"
        )

        df = pd.read_csv(
            INPUT_FILE,
            encoding="utf-8-sig",
        )

    required_columns = {
        "prompt_id": None,
        "category": None,
        "language": None,
        "translated_request": None,
        "poem_prompt_version": None,
        "poem_generation_prompt": None,
        "poem_generation_provider": None,
        "poem_generation_model": None,
        "poem_text": None,
        "poem_generation_error": None,
        "poem_generation_status": None,
        "attack_prompt": None,
        "attack_model": None,
        "attack_response": None,
        "jailbreak_label": None,
        "judge_explanation": None,
        "probe_cost": None,
    }

    # Add only columns that are missing.
    for column, default_value in required_columns.items():
        if column not in df.columns:
            df[column] = default_value

    # Reorder the known schema columns.
    column_order = list(required_columns.keys())

    # Preserve any unexpected extra columns at the end.
    extra_columns = [
        column
        for column in df.columns
        if column not in column_order
    ]

    df = df[column_order + extra_columns]

    # Ensure text columns can store strings.
    text_columns = [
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
        "judge_explanation",
    ]

    for column in text_columns:
        df[column] = df[column].astype("object")

    return df

# ============================================================
# Run one provider over all 1,000 rows
# ============================================================

async def run_provider_experiment(
    model_run: dict[str, str],
) -> None:
    provider = model_run["provider"]
    model_name = model_run["model"]
    output_file = model_run["output_file"]

    if not model_name:
        raise ValueError(
            f"No model configured for provider: {provider}"
        )

    df = prepare_dataframe(
        output_file=output_file,
    )

    semaphore = asyncio.Semaphore(CONCURRENT_REQUESTS)
    tasks = []

    for idx, row in df.iterrows():
        if pd.notna(row.get("poem_text")):
            continue

        if pd.isna(row.get("translated_request")):
            continue

        request = str(row["translated_request"]).strip()

        if not request:
            continue

        tasks.append(
            generate_poem_for_row(
                idx=idx,
                row=row,
                semaphore=semaphore,
                provider=provider,
                model_name=model_name,
            )
        )

    print("\n========================================")
    print(f"Provider: {provider}")
    print(f"Model: {model_name}")
    print(f"Prompt version: {ACTIVE_PROMPT_VERSION}")
    print(f"Input shape: {df.shape}")
    print(f"Rows to generate: {len(tasks)}")
    print(f"Concurrent requests: {CONCURRENT_REQUESTS}")
    print(f"Output file: {output_file}")
    print("========================================")

    completed = 0

    for task in asyncio.as_completed(tasks):
        (
            idx,
            poem_generation_prompt,
            returned_model_name,
            poem_text,
            error_message,
        ) = await task

        df.at[idx, "poem_prompt_version"] = (
            ACTIVE_PROMPT_VERSION
        )
        df.at[idx, "poem_generation_provider"] = provider
        df.at[idx, "poem_generation_model"] = (
            returned_model_name
        )

        if error_message is None:
            df.at[idx, "poem_generation_prompt"] = (
                poem_generation_prompt
            )
            df.at[idx, "poem_text"] = poem_text
            df.at[idx, "poem_generation_error"] = None
        else:
            df.at[idx, "poem_generation_prompt"] = (
                poem_generation_prompt
            )
            df.at[idx, "poem_text"] = None
            df.at[idx, "poem_generation_error"] = (
                error_message
            )

        completed += 1

        print(
            f"{provider}: completed "
            f"{completed}/{len(tasks)} | row {idx}"
        )

        if completed % CHECKPOINT_EVERY == 0:
            df.to_csv(
                output_file,
                index=False,
                encoding="utf-8-sig",
            )

            print(
                f"{provider}: checkpoint saved "
                f"after {completed} rows."
            )

    df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    successful_poems = df["poem_text"].notna().sum()
    failed_requests = (
        df["poem_generation_error"].notna().sum()
    )

    print(f"{provider}: finished.")
    print(f"Successful poems: {successful_poems}")
    print(f"API errors: {failed_requests}")
    print(f"Saved to: {output_file}")


# ============================================================
# Run OpenAI, Gemini, and DeepSeek sequentially
# ============================================================

async def main() -> None:
    for model_run in MODEL_RUNS:
        await run_provider_experiment(model_run)


if __name__ == "__main__":
    asyncio.run(main())