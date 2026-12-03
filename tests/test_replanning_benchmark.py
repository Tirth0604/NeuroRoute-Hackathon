import asyncio

from benchmarks.replanning import benchmark


def test_replanning_benchmark_distinguishes_routing_from_recovery():
    report = asyncio.run(benchmark(1))
    by_policy = report["by_policy"]
    assert by_policy["static"]["correct"] == 2
    assert by_policy["dynamic-verified"]["correct"] == 3
    assert by_policy["dynamic"]["correct"] == 5
    assert by_policy["dynamic"]["model_calls"] == 6
