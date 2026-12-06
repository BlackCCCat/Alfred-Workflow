import json
import os
from datetime import datetime
from pathlib import Path


OWNER = "amzxyz"
GITHUB_REPO = "rime_wanxiang"
CNB_REPO = "rime-wanxiang"
MODEL_REPO = "RIME-LMDG"
MODEL_TAG = "LTS"
MODEL_FILE = "wanxiang-lts-zh-hans.gram"
WORKFLOW_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(os.environ["WANXIANG_CACHE_DIR"]) if "WANXIANG_CACHE_DIR" in os.environ else WORKFLOW_DIR / "cache"
RUNTIME_SETTINGS_FILE = CACHE_DIR / "runtime_settings.json"

GITHUB_RELEASES_API = f"https://api.github.com/repos/{OWNER}/{GITHUB_REPO}/releases"
GITHUB_MODEL_API = f"https://api.github.com/repos/{OWNER}/{MODEL_REPO}/releases/tags/{MODEL_TAG}"
CNB_RELEASES_API = f"https://cnb.cool/{OWNER}/{CNB_REPO}/-/releases"
CNB_API_RELEASE_TAGS_API = f"https://api.cnb.cool/{OWNER}/{CNB_REPO}/-/releases/tags"
GITHUB_DOWNLOAD_ACCELERATORS = {
    "gh-proxy": "https://gh-proxy.com/",
}

REQUEST_TIMEOUT = 30

CNB_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept": "application/vnd.cnb.web+json",
}

CNB_API_HEADERS = {
    "User-Agent": "Alfred-Rime-Wanxiang-Updater/4.0",
    "Accept": "application/json",
}

GITHUB_HEADERS = {
    "User-Agent": "Alfred-Rime-Wanxiang-Updater/4.0",
    "Accept": "application/vnd.github+json",
}

GITHUB_TOKEN = (os.getenv("github_token") or "").strip()
CNB_TOKEN = (os.getenv("cnb_token") or GITHUB_TOKEN).strip()
if CNB_TOKEN:
    CNB_API_HEADERS["Authorization"] = f"Bearer {CNB_TOKEN}"
if GITHUB_TOKEN:
    GITHUB_HEADERS["Authorization"] = f"Bearer {GITHUB_TOKEN}"

SCHEMA_LABELS = {
    "base": "标准版",
    "moqi": "墨奇辅助码",
    "flypy": "小鹤辅助码",
    "zrm": "自然码辅助码",
    "tiger": "虎码辅助码",
    "wubi": "五笔辅助码",
    "hanxin": "汉心辅助码",
    "shouyou": "首右辅助码",
}

ENGINE_LABELS = {
    "squirrel": "鼠须管 Squirrel",
    "cobra": "元书 Cobra",
    "fcitx5": "小企鹅 Fcitx5",
}

RUNTIME_OPTIONS = {
    "engine": set(ENGINE_LABELS),
    "source": {"cnb", "github"},
    "schema": set(SCHEMA_LABELS),
    "github_download_accelerator": {"none", *GITHUB_DOWNLOAD_ACCELERATORS},
}

SCHEME_ASSETS = {
    "base": "rime-wanxiang-base.zip",
    "moqi": "rime-wanxiang-moqi-fuzhu.zip",
    "flypy": "rime-wanxiang-flypy-fuzhu.zip",
    "zrm": "rime-wanxiang-zrm-fuzhu.zip",
    "tiger": "rime-wanxiang-tiger-fuzhu.zip",
    "wubi": "rime-wanxiang-wubi-fuzhu.zip",
    "hanxin": "rime-wanxiang-hanxin-fuzhu.zip",
    "shouyou": "rime-wanxiang-shouyou-fuzhu.zip",
}

DICT_ASSETS = {
    "base": "base-dicts.zip",
    "moqi": "pro-moqi-fuzhu-dicts.zip",
    "flypy": "pro-flypy-fuzhu-dicts.zip",
    "zrm": "pro-zrm-fuzhu-dicts.zip",
    "tiger": "pro-tiger-fuzhu-dicts.zip",
    "wubi": "pro-wubi-fuzhu-dicts.zip",
    "hanxin": "pro-hanxin-fuzhu-dicts.zip",
    "shouyou": "pro-shouyou-fuzhu-dicts.zip",
}

DEFAULT_EXCLUDES = [
    "custom/user_exclude_file.txt",
    "lua/sequence.userdb",
    "lua/sequence.txt",
    "lua/input_stats.lua",
    "zc.userdb",
    "wanxiang.userdb",
    "installation.yaml",
    "user.yaml",
    "default.custom.yaml",
    "wanxiang_pro.custom.yaml",
    "wanxiang_reverse.custom.yaml",
    "wanxiang_mixedcode.custom.yaml",
]

SCHEME_SKIP_FILES = {
    "custom_phrase.txt",
    "squirrel.yaml",
    "weasel.yaml",
    "简纯+.trime.yaml",
}


class RimeConfig:
    @classmethod
    def runtime_engine(cls) -> str:
        data = load_runtime_settings()
        engine = (data.get("engine") or "").strip().lower()
        return engine if engine in ENGINE_LABELS else ""

    @classmethod
    def engine(cls) -> str:
        runtime_engine = cls.runtime_engine()
        if runtime_engine:
            return runtime_engine
        return (os.getenv("rime_engine") or "squirrel").strip().lower()

    @classmethod
    def source(cls) -> str:
        runtime_source = load_runtime_settings().get("source")
        if runtime_source in RUNTIME_OPTIONS["source"]:
            return runtime_source
        source = (os.getenv("source") or os.getenv("download_source") or "cnb").strip().lower()
        return source if source in {"cnb", "github"} else "cnb"

    @classmethod
    def github_download_accelerator(cls) -> str:
        runtime_accelerator = load_runtime_settings().get("github_download_accelerator")
        if runtime_accelerator in RUNTIME_OPTIONS["github_download_accelerator"]:
            return "" if runtime_accelerator == "none" else runtime_accelerator
        accelerator = (
            os.getenv("github_download_accelerator")
            or os.getenv("github_proxy")
            or ""
        ).strip().lower()
        if accelerator in {"none", "off", "false", "0"}:
            return ""
        return accelerator if accelerator in GITHUB_DOWNLOAD_ACCELERATORS else ""

    @classmethod
    def github_download_accelerator_url(cls) -> str:
        return GITHUB_DOWNLOAD_ACCELERATORS.get(cls.github_download_accelerator(), "")

    @classmethod
    def schema(cls) -> str:
        runtime_schema = load_runtime_settings().get("schema")
        if runtime_schema in RUNTIME_OPTIONS["schema"]:
            return runtime_schema
        schema = (os.getenv("schema") or "moqi").strip().lower()
        return schema if schema in SCHEMA_LABELS else "moqi"

    @classmethod
    def schema_label(cls) -> str:
        return SCHEMA_LABELS[cls.schema()]

    @classmethod
    def scheme_asset(cls) -> str:
        return SCHEME_ASSETS[cls.schema()]

    @classmethod
    def dict_asset(cls) -> str:
        return DICT_ASSETS[cls.schema()]

    @classmethod
    def setting_dir(cls) -> Path:
        custom_dir = (os.getenv("rime_user_dir") or "").strip()
        if custom_dir:
            return Path(custom_dir).expanduser()

        home = Path.home()
        engine = cls.engine()
        if engine == "squirrel":
            return home / "Library" / "Rime"
        if engine == "cobra":
            return home / "Library" / "Application Support" / "com.ihsiao.inputmethod.Cobra" / "RimeUserData"
        if engine in {"fcitx", "fcitx5"}:
            return home / ".local" / "share" / "fcitx5" / "rime"
        return home / "Library" / "Rime"

    @classmethod
    def dict_dir(cls) -> Path:
        return cls.setting_dir() / "dicts"


def load_runtime_settings() -> dict:
    path = RUNTIME_SETTINGS_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def set_runtime_option(option: str, value: str) -> None:
    value = (value or "").strip().lower()
    if option not in RUNTIME_OPTIONS or value not in RUNTIME_OPTIONS[option]:
        raise ValueError(f"无效的运行配置：{option}={value}")
    data = load_runtime_settings()
    data[option] = value
    _write_runtime_settings(data)


def clear_runtime_option(option: str) -> None:
    if option not in RUNTIME_OPTIONS:
        raise ValueError(f"无效的运行配置：{option}")
    data = load_runtime_settings()
    data.pop(option, None)
    _write_runtime_settings(data)


def _write_runtime_settings(data: dict) -> None:
    if not any(key != "updated_at" for key in data):
        RUNTIME_SETTINGS_FILE.unlink(missing_ok=True)
        return
    data["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    RUNTIME_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = RUNTIME_SETTINGS_FILE.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(RUNTIME_SETTINGS_FILE)


def set_runtime_engine(engine: str) -> None:
    set_runtime_option("engine", engine)


def clear_runtime_engine() -> None:
    clear_runtime_option("engine")
