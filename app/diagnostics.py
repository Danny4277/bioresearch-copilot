"""Resource diagnostics for deployment testing (v0.1.1 Step 6).

Community Cloud shows an app's logs but no memory or CPU figures, so the app measures
itself: process RSS and peak, process CPU time, and — where the container exposes them —
the cgroup's memory limit, current usage and CPU quota. Each fresh report logs one line per
pipeline stage and one summary line to stdout (the app's Cloud log):

    biocopilot.metrics event=stage stage=embedding seconds=157.4 rss_mb=1524 ...

Nothing else is logged: no question, report text, key, token, IP or session id.
``BIOCOPILOT_DIAGNOSTICS=1`` (environment or secret) also shows these figures in a sidebar
expander, for the testing period only.

No Streamlit import.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

try:
    import resource  # Unix only
except ImportError:  # Windows: see _windows_peak_rss_bytes and time.process_time
    resource = None

ENV_DIAGNOSTICS = "BIOCOPILOT_DIAGNOSTICS"
log = logging.getLogger("biocopilot.metrics")
if not log.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    log.propagate = False

_STARTED = time.time()
_LOCK = threading.Lock()
_COUNT = 0
#: The last few report summaries in this process (figures only, never content).
RECENT: deque[dict] = deque(maxlen=10)


def next_report_no() -> int:
    global _COUNT
    with _LOCK:
        _COUNT += 1
        return _COUNT


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _mb(value: int | None) -> float | None:
    return None if value is None else round(value / (1024 * 1024), 1)


def rss_mb() -> float | None:
    status = _read("/proc/self/status")
    if status:
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    return None


def _windows_peak_rss_bytes() -> int:
    """Peak working set of this process (Windows), or 0 if it cannot be read."""
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32")  # own instance: no global prototypes changed
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []
        info = kernel32.K32GetProcessMemoryInfo
        info.restype = wintypes.BOOL
        info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        if info(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize)
    except Exception:
        pass
    return 0


def peak_rss_mb() -> float:
    if resource is None:
        return round(_windows_peak_rss_bytes() / (1024 * 1024), 1)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def cpu_seconds() -> float:
    if resource is None:
        return time.process_time()  # user + system time of this process
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def cgroup() -> dict[str, float | None]:
    """Container limits and usage (cgroup v2, then v1). ``None`` where not exposed."""
    limit = _read("/sys/fs/cgroup/memory.max") or _read(
        "/sys/fs/cgroup/memory/memory.limit_in_bytes"
    )
    current = _read("/sys/fs/cgroup/memory.current") or _read(
        "/sys/fs/cgroup/memory/memory.usage_in_bytes"
    )
    peak = _read("/sys/fs/cgroup/memory.peak") or _read(
        "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"
    )
    cpus = None
    quota = _read("/sys/fs/cgroup/cpu.max")
    if quota:
        q, _, period = quota.partition(" ")
        if q != "max" and period:
            cpus = round(int(q) / int(period), 3)
    else:
        q, period = (
            _read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"),
            _read("/sys/fs/cgroup/cpu/cpu.cfs_period_us"),
        )
        if q and period and int(q) > 0:
            cpus = round(int(q) / int(period), 3)

    def num(v):
        return int(v) if v and v.isdigit() else None

    lim = num(limit)
    if lim is not None and lim > 1 << 60:  # "unlimited" in cgroup v1
        lim = None
    return {
        "memory_limit_mb": _mb(lim),
        "memory_current_mb": _mb(num(current)),
        "memory_peak_mb": _mb(num(peak)),
        "cpu_quota_cores": cpus,
        "cpus_visible": os.cpu_count(),
    }


def snapshot() -> dict:
    return {
        "uptime_s": round(time.time() - _STARTED, 1),
        "rss_mb": rss_mb(),
        "peak_rss_mb": peak_rss_mb(),
        "cpu_s": round(cpu_seconds(), 1),
        **cgroup(),
    }


def _fmt(fields: dict) -> str:
    return " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def emit(event: str, **fields) -> None:
    log.info(_fmt({"event": event, **fields}))


class ReportMeter:
    """Times one fresh report by stage, from the pipeline's own progress events.

    Search and embedding alternate query by query, so time is summed per stage name.
    CPU utilisation is CPU seconds / wall seconds (1.0 = one core fully busy; up to the
    container's core count)."""

    def __init__(self, report_no: int, key_source: str):
        self.report_no = report_no
        self.key_source = key_source
        self.totals: dict[str, dict[str, float]] = {}
        #: Outbound Gemini requests actually sent (retries included; refused ones not).
        self.gemini_requests = 0
        self._stage: str | None = None
        self._stage_t = self._start_t = time.perf_counter()
        self._stage_cpu = self._start_cpu = cpu_seconds()
        emit("report_start", report=report_no, key_source=key_source, **snapshot())

    def stage(self, name: str) -> None:
        if name == self._stage:
            return
        self._close()
        self._stage, self._stage_t, self._stage_cpu = name, time.perf_counter(), cpu_seconds()

    def _close(self) -> None:
        if self._stage is None:
            return
        row = self.totals.setdefault(self._stage, {"seconds": 0.0, "cpu_s": 0.0})
        row["seconds"] += time.perf_counter() - self._stage_t
        row["cpu_s"] += cpu_seconds() - self._stage_cpu
        self._stage = None

    def finish(self, status: str) -> dict:
        self._close()
        for name, row in self.totals.items():
            wall = row["seconds"]
            emit(
                "stage",
                report=self.report_no,
                stage=name,
                seconds=round(wall, 2),
                cpu_util=round(row["cpu_s"] / wall, 2) if wall > 0 else None,
            )
        wall = time.perf_counter() - self._start_t
        cpu = cpu_seconds() - self._start_cpu
        summary = {
            "report": self.report_no,
            "key_source": self.key_source,
            "status": status,
            "gemini_requests": self.gemini_requests,
            "seconds": round(wall, 1),
            "cpu_util": round(cpu / wall, 2) if wall > 0 else None,
            **snapshot(),
        }
        emit("report", **summary)
        RECENT.append(summary)
        return summary
