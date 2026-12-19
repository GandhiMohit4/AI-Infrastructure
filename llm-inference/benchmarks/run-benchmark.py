
import argparse
import asyncio
import json
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import AsyncOpenAI


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    index = min(int((p / 100) * len(ordered)), len(ordered) - 1)
    return round(ordered[index], 4)


def average(values):
    return round(statistics.mean(values), 4) if values else None


async def run_request(client, config, semaphore, request_id):
    async with semaphore:
        started = time.perf_counter()
        first_token_time = None
        content_chunks = 0
        output_text = ""
        usage = None
        error = None

        try:
            stream = await client.chat.completions.create(
                model=config["model"],
                messages=[
                    {
                        "role": "user",
                        "content": config["prompt"]
                    }
                ],
                max_tokens=config["max_tokens"],
                temperature=config.get("temperature", 0),
                stream=True,
                stream_options={"include_usage": True},
                timeout=config.get("request_timeout_seconds", 300)
            )

            async for chunk in stream:
                if chunk.usage:
                    usage = chunk.usage

                if not chunk.choices:
                    continue

                delta = chunk.choices[0].delta
                if delta.content:
                    if first_token_time is None:
                        first_token_time = time.perf_counter()
                    content_chunks += 1
                    output_text += delta.content

            completed = time.perf_counter()

            latency = completed - started
            ttft = (
                first_token_time - started
                if first_token_time is not None
                else None
            )

            output_tokens = (
                usage.completion_tokens
                if usage is not None
                else None
            )

            # Approximation: streamed content chunks are not guaranteed
            # to correspond one-to-one with generated tokens.
            tpot = None
            if (
                first_token_time is not None
                and content_chunks > 1
            ):
                tpot = (
                    (completed - first_token_time)
                    / (content_chunks - 1)
                )

            return {
                "request_id": request_id,
                "status": "success",
                "latency_seconds": round(latency, 4),
                "ttft_seconds": round(ttft, 4) if ttft is not None else None,
                "output_tokens": output_tokens,
                "streamed_content_chunks": content_chunks,
                "tpot_seconds_approx": round(tpot, 4) if tpot is not None else None,
                "output_preview": output_text[:200]
            }

        except Exception as exc:
            return {
                "request_id": request_id,
                "status": "error",
                "error": str(exc),
                "latency_seconds": round(time.perf_counter() - started, 4)
            }


async def main():
    parser = argparse.ArgumentParser(
        description="Benchmark a vLLM OpenAI-compatible endpoint"
    )
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    config_path = Path(args.config)
    output_path = Path(args.output)

    with config_path.open() as file:
        config = json.load(file)

    api_key = os.getenv("VLLM_API_KEY")
    if not api_key:
        raise RuntimeError("Set VLLM_API_KEY before running the benchmark")

    client = AsyncOpenAI(
        base_url=config["base_url"],
        api_key=api_key,
        timeout=config.get("request_timeout_seconds", 300)
    )

    # Confirm that the configured model is available.
    models = await client.models.list()
    available_models = [model.id for model in models.data]

    if config["model"] not in available_models:
        raise RuntimeError(
            f"Model {config['model']} not found. "
            f"Available models: {available_models}"
        )

    print(f"\nBenchmark: {config['name']}")
    print(f"Model: {config['model']}")
    print(f"Concurrency: {config['concurrency']}")
    print(f"Requests: {config['num_prompts']}")

    semaphore = asyncio.Semaphore(config["concurrency"])

    # Warm-up requests are excluded from measured results.
    print("\nRunning warm-up requests...")
    for i in range(config.get("warmup_requests", 0)):
        result = await run_request(client, config, semaphore, f"warmup-{i + 1}")
        print(f"Warm-up {i + 1}: {result['status']}")

    # Measured requests.
    print("\nRunning measured requests...")
    start_time = time.perf_counter()

    tasks = [
        run_request(client, config, semaphore, i + 1)
        for i in range(config["num_prompts"])
    ]

    results = await asyncio.gather(*tasks)
    total_duration = time.perf_counter() - start_time

    successful = [r for r in results if r["status"] == "success"]
    failed = [r for r in results if r["status"] == "error"]

    latencies = [r["latency_seconds"] for r in successful]
    ttfts = [
        r["ttft_seconds"]
        for r in successful
        if r["ttft_seconds"] is not None
    ]
    tpot_values = [
        r["tpot_seconds_approx"]
        for r in successful
        if r["tpot_seconds_approx"] is not None
    ]

    token_counts = [
        r["output_tokens"]
        for r in successful
        if r["output_tokens"] is not None
    ]

    total_output_tokens = sum(token_counts)

    summary = {
        "benchmark": config["name"],
        "model": config["model"],
        "concurrency": config["concurrency"],
        "total_requests": config["num_prompts"],
        "successful_requests": len(successful),
        "failed_requests": len(failed),
        "total_duration_seconds": round(total_duration, 4),
        "requests_per_second": round(
            len(successful) / total_duration, 4
        ) if total_duration else None,
        "total_output_tokens": total_output_tokens,
        "output_tokens_per_second": round(
            total_output_tokens / total_duration, 4
        ) if total_duration and token_counts else None,
        "latency_avg_seconds": average(latencies),
        "latency_p50_seconds": percentile(latencies, 50),
        "latency_p95_seconds": percentile(latencies, 95),
        "ttft_avg_seconds": average(ttfts),
        "ttft_p50_seconds": percentile(ttfts, 50),
        "ttft_p95_seconds": percentile(ttfts, 95),
        "tpot_avg_seconds_approx": average(tpot_values)
    }

    output = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "config": config,
        "summary": summary,
        "requests": results
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as file:
        json.dump(output, file, indent=2)

    print("\n========== BENCHMARK SUMMARY ==========")
    print(json.dumps(summary, indent=2))
    print(f"\nResults saved to: {output_path}")

    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
