"""Local resource usage: CPU, memory, disk, optional NVIDIA GPU."""
import os
import shutil
import subprocess
import time

import psutil

from . import config

_gpu_cache = {"at": 0.0, "value": None}
psutil.cpu_percent(interval=None)  # prime the counter


def gpu():
    if time.time() - _gpu_cache["at"] < 3:
        return _gpu_cache["value"]
    value = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run(
                [exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3).stdout
            value = []
            for line in out.strip().splitlines():
                name, util, used, total, temp = [x.strip() for x in line.split(",")]
                value.append({"name": name, "utilization": float(util), "memory_used_mb": float(used),
                              "memory_total_mb": float(total), "temperature_c": float(temp)})
        except Exception:
            value = None
    _gpu_cache.update(at=time.time(), value=value)
    return value


def snapshot():
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(config.DATA_DIR if config.DATA_DIR.exists() else config.ROOT))
    proc = psutil.Process(os.getpid())
    ollama_rss = 0
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            if "ollama" in (p.info["name"] or "").lower() and p.info["memory_info"]:
                ollama_rss += p.info["memory_info"].rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    db_size = config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "cpu_count": psutil.cpu_count(),
        "memory": {"total": vm.total, "used": vm.total - vm.available, "percent": vm.percent},
        "disk": {"total": disk.total, "used": disk.used, "percent": disk.percent},
        "app_memory": proc.memory_info().rss,
        "ollama_memory": ollama_rss,
        "database_bytes": db_size,
        "gpu": gpu(),
    }
