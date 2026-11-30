#!/usr/bin/python3
import fcntl
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path


WORKFLOW_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKFLOW_DIR / "src"))

from config import RimeConfig
from wanxiang import WanxiangError, asset_needs_update, component_label, latest_asset, list_releases


CHECK_STATE_FILE = WORKFLOW_DIR / "cache" / "ui_update_check.json"
CHECK_LOCK_FILE = WORKFLOW_DIR / "cache" / "ui_update_check.lock"
CHECK_STALE_SECONDS = 10 * 60


def read_check_state():
    try:
        data = json.loads(CHECK_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_check_state(data, expected_id=None):
    CHECK_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with CHECK_LOCK_FILE.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if expected_id is not None and read_check_state().get("id") != expected_id:
            return False
        temporary = CHECK_STATE_FILE.with_name(f"{CHECK_STATE_FILE.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(CHECK_STATE_FILE)
        finally:
            temporary.unlink(missing_ok=True)
    return True


def start_check(display_task_id="", after_task_id=""):
    check_id = uuid.uuid4().hex
    state = {
        "id": check_id,
        "status": "checking",
        "started_at": time.time(),
        "display_task_id": display_task_id,
        "after_task_id": after_task_id,
    }
    write_check_state(state)
    try:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), check_id],
            cwd=str(WORKFLOW_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        state.update(status="completed", updates=[], errors={"all": f"无法启动检查进程：{exc}"})
        write_check_state(state, expected_id=check_id)
    return state


def select_task(task_id):
    state = read_check_state()
    if state.get("status") == "checking":
        state.update(id=uuid.uuid4().hex, status="idle")
    state.update(display_task_id=task_id, after_task_id="")
    write_check_state(state)


def check_updates():
    updates = []
    errors = {}
    source = RimeConfig.source()
    try:
        releases = list_releases(include_model=source == "cnb")
    except (OSError, ValueError, WanxiangError) as exc:
        releases = None
        for component in (("scheme", "dict", "model") if source == "cnb" else ("scheme", "dict")):
            errors[component] = str(exc)

    for component in ("scheme", "dict", "model"):
        if releases is None and (source == "cnb" or component != "model"):
            continue
        try:
            asset = latest_asset(component, releases=releases)
            if asset_needs_update(asset):
                updates.append({"component": component, "tag": asset.tag, "name": asset.name})
        except (OSError, ValueError, WanxiangError) as exc:
            errors[component] = str(exc)
    return updates, errors


def render_check(state):
    if state.get("status") == "checking":
        if time.time() - state.get("started_at", 0) < CHECK_STALE_SECONDS:
            return "正在检查更新…"
        return "检查更新超时，请重新打开面板。"
    if state.get("status") != "completed":
        return "暂无更新信息"

    updates = state.get("updates") or []
    errors = state.get("errors") or {}
    if updates:
        lines = ["### 待更新"]
        lines.extend(f"- {component_label(item['component'])}：{item['tag']} · {item['name']}" for item in updates)
    elif not errors:
        lines = ["当前已是最新。"]
    else:
        lines = []
    if errors:
        lines.append("### 检查失败")
        lines.extend(f"- {component_label(component)}：{error}" for component, error in errors.items())
    return "\n".join(lines)


def run_check(check_id):
    try:
        updates, errors = check_updates()
    except Exception as exc:
        updates, errors = [], {"all": f"{type(exc).__name__}: {exc}"}
    state = read_check_state()
    if state.get("id") == check_id and state.get("status") == "checking":
        state.update(status="completed", updates=updates, errors=errors)
        write_check_state(state, expected_id=check_id)


if __name__ == "__main__" and len(sys.argv) > 1:
    run_check(sys.argv[1])
