import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

from config import BASE_DIR, DAILY_LOG_PATH, load_config

DAILY_LABEL = "com.yangxinqian.ai-daily-bark"
LAUNCH_AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
DAILY_PLIST_PATH = LAUNCH_AGENTS_DIR / f"{DAILY_LABEL}.plist"
PYTHON_BIN = sys.executable or "/usr/bin/python3"


def _uid() -> int:
    return os.getuid()


def _run_launchctl(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["launchctl"] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def sync_daily_schedule(cfg: Dict[str, Any] = None) -> Dict[str, Any]:
    if cfg is None:
        cfg = load_config()
    LAUNCH_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    domain_target = f"gui/{_uid()}/{DAILY_LABEL}"

    # Unload existing agent if loaded
    _run_launchctl(["bootout", domain_target])

    if not cfg.get("schedule_enabled", True):
        if DAILY_PLIST_PATH.exists():
            try:
                DAILY_PLIST_PATH.unlink()
            except Exception:
                pass
        return {
            "enabled": False,
            "loaded": False,
            "hour": cfg["schedule_hour"],
            "minute": cfg["schedule_minute"],
            "time_text": f"{cfg['schedule_hour']:02d}:{cfg['schedule_minute']:02d}",
            "plist_path": str(DAILY_PLIST_PATH),
            "message": "每日定时推送已暂停",
        }

    plist_data = {
        "Label": DAILY_LABEL,
        "ProgramArguments": [PYTHON_BIN, str(BASE_DIR / "run_daily.py")],
        "WorkingDirectory": str(BASE_DIR),
        "StartCalendarInterval": {
            "Hour": int(cfg["schedule_hour"]),
            "Minute": int(cfg["schedule_minute"]),
        },
        "StandardOutPath": str(DAILY_LOG_PATH),
        "StandardErrorPath": str(DAILY_LOG_PATH),
        "RunAtLoad": False,
    }
    with open(DAILY_PLIST_PATH, "wb") as f:
        plistlib.dump(plist_data, f)

    boot = _run_launchctl(["bootstrap", f"gui/{_uid()}", str(DAILY_PLIST_PATH)])
    loaded = boot.returncode == 0
    if not loaded:
        # Fallback check if already registered
        chk = _run_launchctl(["print", domain_target])
        loaded = chk.returncode == 0

    time_text = f"{int(cfg['schedule_hour']):02d}:{int(cfg['schedule_minute']):02d}"
    return {
        "enabled": True,
        "loaded": loaded,
        "hour": int(cfg["schedule_hour"]),
        "minute": int(cfg["schedule_minute"]),
        "time_text": time_text,
        "plist_path": str(DAILY_PLIST_PATH),
        "message": f"已激活系统定时任务：每天 {time_text} 自动推送"
        if loaded
        else f"已写入配置，但系统加载提示：{boot.stderr.strip()}",
    }


def get_schedule_status() -> Dict[str, Any]:
    cfg = load_config()
    domain_target = f"gui/{_uid()}/{DAILY_LABEL}"
    chk = _run_launchctl(["print", domain_target])
    loaded = chk.returncode == 0
    time_text = f"{int(cfg['schedule_hour']):02d}:{int(cfg['schedule_minute']):02d}"
    return {
        "enabled": bool(cfg.get("schedule_enabled", True)),
        "loaded": loaded,
        "hour": int(cfg["schedule_hour"]),
        "minute": int(cfg["schedule_minute"]),
        "time_text": time_text,
        "plist_exists": DAILY_PLIST_PATH.exists(),
        "plist_path": str(DAILY_PLIST_PATH),
    }
