"""Process boundary between the Tinycast view and the shared updater."""
import fcntl
import json
import os
import sys
from pathlib import Path


def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main():
    cache_dir, operation = sys.argv[1:3]
    os.environ["WANXIANG_CACHE_DIR"] = cache_dir

    from config import ENGINE_LABELS, RimeConfig
    from main import run
    from wanxiang import WanxiangError, current_record, list_component_assets, source_label

    args = sys.argv[3:]
    if operation == "versions":
        (component,) = args
        if component not in {"scheme", "dict", "model"}:
            raise ValueError("未知更新组件")
        emit(assets=[
            {"tag": asset.tag, "name": asset.name, "date": asset.display_time, "notes": asset.body}
            for asset in list_component_assets(component)
        ])
        return
    if operation == "status":
        engine = RimeConfig.engine()
        records = {}
        for component in ("scheme", "dict", "model"):
            record = current_record(component)
            records[component] = {
                key: record.get(key, "") for key in ("tag", "updated_at")
            }
        emit(status={
            "engine": ENGINE_LABELS.get(engine, engine),
            "source": source_label(),
            "scheme": RimeConfig.schema_label(),
            "directory": str(RimeConfig.setting_dir().resolve()),
            "records": records,
        })
        return
    if operation not in {"all", "deploy", "scheme", "dict", "model"}:
        raise ValueError("未知更新操作")

    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "update.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WanxiangError("已有万象更新任务正在运行。") from None

        command = "@".join((operation, *args))
        messages, notes = run(command, log=lambda message: emit(log=message))
        emit(messages=messages, notes=notes)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        emit(error=str(error))
        sys.exit(1)
