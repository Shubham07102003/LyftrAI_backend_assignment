from collections import defaultdict
from threading import Lock
from typing import DefaultDict, Dict, Tuple


class MetricsRegistry:
    def __init__(self) -> None:
        self._http_counts: DefaultDict[Tuple[str, int], int] = defaultdict(int)
        self._webhook_counts: DefaultDict[str, int] = defaultdict(int)
        self._latency_sum_ms: float = 0.0
        self._latency_count: int = 0
        self._lock = Lock()

    def inc_http_request(self, path: str, status: int) -> None:
        with self._lock:
            self._http_counts[(path, status)] += 1

    def inc_webhook_result(self, result: str) -> None:
        with self._lock:
            self._webhook_counts[result] += 1

    def observe_latency(self, path: str, status: int, latency_ms: float) -> None:
        with self._lock:
            self._latency_sum_ms += latency_ms
            self._latency_count += 1

    def snapshot(self) -> Dict[str, object]:
        with self._lock:
            return {
                "http_counts": dict(self._http_counts),
                "webhook_counts": dict(self._webhook_counts),
                "latency_sum": self._latency_sum_ms,
                "latency_count": self._latency_count,
            }

    def render(self) -> str:
        snap = self.snapshot()
        lines = []
        http_counts: Dict[Tuple[str, int], int] = snap["http_counts"]  # type: ignore[assignment]
        webhook_counts: Dict[str, int] = snap["webhook_counts"]  # type: ignore[assignment]

        if http_counts:
            for (path, status), count in sorted(http_counts.items()):
                lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {count}')
        else:
            lines.append('http_requests_total{path="*",status="*"} 0')

        if webhook_counts:
            for result, count in sorted(webhook_counts.items()):
                lines.append(f'webhook_requests_total{{result="{result}"}} {count}')
        else:
            lines.append('webhook_requests_total{result="*"} 0')

        latency_sum = snap["latency_sum"]  # type: ignore[assignment]
        latency_count = snap["latency_count"]  # type: ignore[assignment]
        lines.append(f'request_latency_ms_sum {latency_sum:.6f}')
        lines.append(f'request_latency_ms_count {latency_count}')
        avg = (latency_sum / latency_count) if latency_count else 0.0
        lines.append(f'request_latency_ms_avg {avg:.6f}')
        return "\n".join(lines) + "\n"
