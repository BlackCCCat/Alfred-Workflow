import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import (
    CNB_API_HEADERS,
    CNB_API_RELEASE_TAGS_API,
    CNB_HEADERS,
    CNB_RELEASES_API,
    CNB_TOKEN,
    DEFAULT_EXCLUDES,
    GITHUB_HEADERS,
    GITHUB_MODEL_API,
    GITHUB_RELEASES_API,
    MODEL_FILE,
    REQUEST_TIMEOUT,
    SCHEME_SKIP_FILES,
    RimeConfig,
)


WORKFLOW_DIR = Path(__file__).resolve().parent.parent
CNB_RELEASE_DETAIL_CACHE = {}


class WanxiangError(Exception):
    pass


socket.setdefaulttimeout(REQUEST_TIMEOUT)


@contextmanager
def request_deadline(url: str):
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, "SIGALRM"):
        yield
        return

    previous_handler = signal.getsignal(signal.SIGALRM)

    def timeout_handler(_signum, _frame):
        raise TimeoutError(f"请求超时：{url} 超过 {REQUEST_TIMEOUT} 秒")

    signal.signal(signal.SIGALRM, timeout_handler)
    signal.setitimer(signal.ITIMER_REAL, REQUEST_TIMEOUT)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


@dataclass(frozen=True)
class Asset:
    component: str
    tag: str
    release_title: str
    name: str
    url: str
    size: int
    updated_at: str
    identity: str = ""
    body: str = ""

    @property
    def display_time(self) -> str:
        if not self.updated_at:
            return "未知时间"
        try:
            dt = datetime.strptime(self.updated_at, "%Y-%m-%dT%H:%M:%SZ")
            return dt.strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            return self.updated_at


def _parse_sort_time(value: str) -> datetime:
    if not value:
        return datetime.min
    cleaned = value.strip()
    for parser in (
        lambda text: datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ"),
        lambda text: datetime.fromisoformat(text.replace("Z", "+00:00")),
        lambda text: datetime.strptime(text, "%Y-%m-%d %H:%M:%S"),
    ):
        try:
            parsed = parser(cleaned)
            if parsed.tzinfo is not None:
                return parsed.replace(tzinfo=None)
            return parsed
        except ValueError:
            continue
    return datetime.min


def source_label() -> str:
    return "CNB" if RimeConfig.source() == "cnb" else "GitHub"


def component_label(component: str) -> str:
    return {
        "scheme": "方案",
        "dict": "词库",
        "model": "模型",
        "all": "全部",
        "deploy": "部署",
    }.get(component, component)


def records_path() -> Path:
    return RimeConfig.setting_dir() / "custom" / "update_records.json"


def legacy_records_path() -> Path:
    return RimeConfig.setting_dir() / "custom" / "alfred_records.json"


def copied_files_path() -> Path:
    return WORKFLOW_DIR / "cache" / "alfred_copied_files.json"


def copied_files_profile_key() -> str:
    return "|".join([RimeConfig.engine(), RimeConfig.source(), RimeConfig.schema()])


def exclude_file_path() -> Path:
    configured = (os.getenv("exclude_file_path") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return WORKFLOW_DIR / "cache" / "user_exclude_file.txt"


def load_records() -> dict:
    path = records_path()
    if not path.exists():
        path = legacy_records_path()
    if not path.exists():
        return {"components": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"components": {}}
    if not isinstance(data, dict):
        return {"components": {}}
    components = data.get("components")
    if not isinstance(components, dict):
        data["components"] = {}
        return data
    for component, record in list(components.items()):
        if isinstance(record, dict) and "current" not in record and "history" not in record:
            components[component] = {"current": record, "history": []}
    return data


def load_copied_files() -> dict:
    path = copied_files_path()
    if not path.exists():
        return {"profiles": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"profiles": {}}
    if not isinstance(data, dict):
        return {"profiles": {}}
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        old_components = data.get("components")
        if isinstance(old_components, dict):
            data = {"profiles": {copied_files_profile_key(): {"components": old_components}}}
        else:
            data["profiles"] = {}
    return data


def save_copied_files(component: str, target_dir: Path, files: list[str]) -> None:
    path = copied_files_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_copied_files()
    profile_key = copied_files_profile_key()
    profiles = data.setdefault("profiles", {})
    profile = profiles.get(profile_key, {})
    if not isinstance(profile, dict):
        profile = {}
    components = profile.get("components")
    if not isinstance(components, dict):
        components = {}
    components[component] = {
        "target_dir": str(target_dir),
        "files": sorted(files),
        "updated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    profile["components"] = components
    profile["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    profiles[profile_key] = profile
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _asset_record(asset: Asset) -> dict:
    return {
        "component": asset.component,
        "source": RimeConfig.source(),
        "source_label": source_label(),
        "schema": RimeConfig.schema(),
        "schema_label": RimeConfig.schema_label(),
        "tag": asset.tag,
        "name": asset.name,
        "updated_at": asset.updated_at,
        "size": asset.size,
        "identity": asset.identity,
        "recorded_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }


def current_record(component: str) -> dict:
    component_data = load_records().get("components", {}).get(component, {})
    if isinstance(component_data, dict):
        current = component_data.get("current")
        if isinstance(current, dict):
            return current
        if "tag" in component_data or "identity" in component_data:
            return component_data
    return {}


def save_record(asset: Asset) -> None:
    path = records_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_records()
    components = data.setdefault("components", {})
    component_data = components.get(asset.component, {})
    if not isinstance(component_data, dict):
        component_data = {}
    history = component_data.get("history") if isinstance(component_data.get("history"), list) else []
    current = component_data.get("current") if isinstance(component_data.get("current"), dict) else None
    if current:
        history = [current, *history]
    component_data["current"] = _asset_record(asset)
    component_data["history"] = history[:20]
    components[asset.component] = component_data
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def asset_needs_update(asset: Asset) -> bool:
    record = current_record(asset.component)
    if not record:
        return True

    expected = _asset_record(asset)
    has_sha256_identity = re.fullmatch(r"[0-9a-fA-F]{64}", asset.identity or "") is not None
    record_identity = str(record.get("identity") or "")
    if (
        asset.component == "model"
        and has_sha256_identity
        and record_identity.lower() == asset.identity.lower()
        and record.get("name") == asset.name
        and asset.size > 0
        and record.get("size") == asset.size
    ):
        model_file = RimeConfig.setting_dir() / MODEL_FILE
        try:
            if model_file.stat().st_size == asset.size:
                return download_cache_path(asset).exists()
        except OSError:
            pass

    keys = ["source", "tag", "name", "identity"]
    if asset.component in {"scheme", "dict"}:
        keys.append("schema")
    if asset.component == "model" and not has_sha256_identity:
        keys.extend(["updated_at", "size"])
    elif not record.get("identity"):
        keys.extend(["updated_at", "size"])
    for key in keys:
        if record.get(key) != expected.get(key):
            return True
    return download_cache_path(asset).exists()


def local_records_summary() -> str:
    components = load_records().get("components", {})
    if not components:
        return "本地记录：暂无"

    lines = []
    for component in ("scheme", "dict", "model"):
        component_data = components.get(component, {})
        record = current_record(component)
        if not record:
            lines.append(f"{component_label(component)}：暂无")
            continue
        tag = record.get("tag") or "未知版本"
        name = record.get("name") or "未知文件"
        updated_at = record.get("updated_at") or "未知时间"
        source = record.get("source_label") or record.get("source") or "未知源"
        history_count = 0
        if isinstance(component_data, dict) and isinstance(component_data.get("history"), list):
            history_count = len(component_data["history"])
        lines.append(f"{component_label(component)}：{tag} / {name} / {updated_at} / {source} / 历史 {history_count} 条")
    return "本地记录：" + "；".join(lines)


def _certificate_verification_failed(exc: Exception) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason)


def request_json(url: str, source: Optional[str] = None, params: Optional[dict] = None):
    request_source = source or RimeConfig.source()
    if request_source == "cnb_api":
        headers = CNB_API_HEADERS
    elif request_source == "cnb":
        headers = CNB_HEADERS
    else:
        headers = GITHUB_HEADERS
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with request_deadline(url):
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                body = response.read().decode("utf-8")
                return json.loads(body), response.headers
    except urllib.error.HTTPError as exc:
        if (exc.code == 403 and urllib.parse.urlparse(url).hostname == "api.github.com"
                and exc.headers.get("X-RateLimit-Remaining") == "0"):
            raise WanxiangError("GitHub API 当前出口 IP 的匿名访问额度已用完；请稍后重试，或在 Workflow 配置中填写 GitHub Token") from exc
        raise WanxiangError(f"请求失败：HTTP {exc.code} {url}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise WanxiangError(str(exc)) from exc
    except (urllib.error.URLError, ssl.SSLCertVerificationError) as exc:
        if _certificate_verification_failed(exc):
            raise WanxiangError(f"Python 证书验证失败：{getattr(exc, 'reason', exc)}") from exc
        raise WanxiangError(f"请求失败：{getattr(exc, 'reason', exc)}") from exc
    except json.JSONDecodeError as exc:
        raise WanxiangError("接口返回不是有效 JSON") from exc


def _release_tag(release: dict) -> str:
    return release.get("tag_name") or release.get("tag_ref", "").split("/")[-1]


def _release_title(release: dict) -> str:
    return release.get("name") or release.get("title") or _release_tag(release)


def _asset_size(asset: dict) -> int:
    return int(asset.get("size") or asset.get("size_in_byte") or asset.get("sizeInByte") or 0)


def _asset_url(asset: dict) -> str:
    if asset.get("browser_download_url"):
        return asset["browser_download_url"]
    if asset.get("brower_download_url"):
        return asset["brower_download_url"]
    if asset.get("path"):
        return "https://cnb.cool" + asset["path"]
    if asset.get("url"):
        return asset["url"]
    return ""


def _download_url(url: str) -> str:
    accelerator = RimeConfig.github_download_accelerator_url()
    if RimeConfig.source() != "github" or not accelerator:
        return url
    if url.startswith(accelerator):
        return url
    return accelerator + url


def download_cache_path(asset: Asset) -> Path:
    cache_key = "\n".join((
        RimeConfig.source(), asset.component, asset.tag, asset.name,
        asset.identity, asset.updated_at, str(asset.size), _download_url(asset.url),
    ))
    return WORKFLOW_DIR / "cache" / "downloads" / f"{hashlib.sha256(cache_key.encode('utf-8')).hexdigest()}.part"


def _download_headers(download_url: str, asset_url: str) -> dict:
    if RimeConfig.source() == "cnb":
        if "api.cnb.cool" in urllib.parse.urlparse(download_url).netloc:
            return CNB_API_HEADERS
        return CNB_HEADERS
    headers = dict(GITHUB_HEADERS)
    if download_url != asset_url:
        headers.pop("Authorization", None)
    return headers


def _normalise_asset(component: str, release: dict, asset: dict) -> Asset:
    hash_algo = (asset.get("hash_algo") or "").lower()
    hash_value = str(asset.get("hash_value") or asset.get("sha256") or "").strip()
    digest = asset.get("digest", "")
    if hash_algo == "sha256" and hash_value:
        identity = hash_value
    elif hash_value:
        identity = hash_value
    elif digest:
        identity = digest.split(":", 1)[-1]
    else:
        identity = str(asset.get("cnb_id") or asset.get("id") or asset.get("asset_id") or "")
    if not identity:
        identity = "|".join(
            [
                _release_tag(release),
                asset.get("name", ""),
                asset.get("updated_at") or release.get("published_at") or "",
                str(_asset_size(asset)),
            ]
        )
    return Asset(
        component=component,
        tag=_release_tag(release),
        release_title=_release_title(release),
        name=asset.get("name", ""),
        url=_asset_url(asset),
        size=_asset_size(asset),
        updated_at=asset.get("updated_at") or release.get("published_at") or "",
        identity=identity,
        body=release.get("body", ""),
    )


def _version_key(tag: str) -> tuple:
    nums = re.findall(r"\d+", tag)
    return tuple(int(num) for num in nums) if nums else (0,)


def _asset_sort_key(asset: Asset) -> tuple:
    return (_parse_sort_time(asset.updated_at), _version_key(asset.tag), asset.tag, asset.name)


def _is_scheme_release(release: dict) -> bool:
    tag = _release_tag(release)
    title = _release_title(release)
    return "万象拼音输入方案" in title and re.fullmatch(r"v\d+\.\d+\.\d+", tag) is not None


def _is_dict_release(release: dict) -> bool:
    tag = _release_tag(release)
    title = _release_title(release)
    return tag in {"dict-nightly", "v1.0.0"} or "词库" in title or "实时全量预览" in title


def _is_model_release(release: dict) -> bool:
    return _release_tag(release) in {"model", "LTS"}


def _extract_cnb_releases(data) -> list[dict]:
    if isinstance(data, list):
        return [release for release in data if isinstance(release, dict)]
    if not isinstance(data, dict):
        return []
    releases = data.get("releases")
    if isinstance(releases, list):
        return [release for release in releases if isinstance(release, dict)]
    if isinstance(data.get("assets"), list) and _release_tag(data):
        return [data]
    return []


def _cnb_release_detail(release: dict) -> dict:
    if not CNB_TOKEN:
        return release
    tag = _release_tag(release)
    if not tag:
        return release
    if tag in CNB_RELEASE_DETAIL_CACHE:
        return CNB_RELEASE_DETAIL_CACHE[tag]

    tag_url = f"{CNB_API_RELEASE_TAGS_API}/{urllib.parse.quote(tag, safe='')}"
    detail, _headers = request_json(tag_url, source="cnb_api")
    detail_releases = _extract_cnb_releases(detail)
    CNB_RELEASE_DETAIL_CACHE[tag] = detail_releases[0] if detail_releases else release
    return CNB_RELEASE_DETAIL_CACHE[tag]


def list_releases(include_model=False) -> list[dict]:
    source = RimeConfig.source()
    if source == "github":
        data, _headers = request_json(GITHUB_RELEASES_API, source="github")
        return data

    first_page, headers = request_json(CNB_RELEASES_API, source="cnb")
    releases = _extract_cnb_releases(first_page)
    if not include_model or any(_is_model_release(release) for release in releases):
        return releases

    page_size = int(headers.get("X-Cnb-Page-Size") or headers.get("X-CNB-Page-Size") or len(releases) or 1)
    total = int(headers.get("X-Cnb-Total") or headers.get("X-CNB-Total") or 0)
    seen_tags = {_release_tag(release) for release in releases}
    page = 2
    while not total or (page - 1) * page_size < total:
        data, _headers = request_json(CNB_RELEASES_API, source="cnb", params={"page": page})
        page_releases = _extract_cnb_releases(data)
        new_releases = [release for release in page_releases if _release_tag(release) not in seen_tags]
        if not new_releases:
            break
        releases.extend(new_releases)
        seen_tags.update(_release_tag(release) for release in new_releases)
        if any(_is_model_release(release) for release in new_releases):
            break
        if not total and len(page_releases) < page_size:
            break
        page += 1
    return releases


def _find_asset(releases: list[dict], component: str, asset_name: str, selected_tag: str = "") -> list[Asset]:
    candidates = []
    for release in releases:
        if selected_tag and _release_tag(release) != selected_tag:
            continue
        if component == "scheme" and not _is_scheme_release(release):
            continue
        if component == "dict" and not _is_dict_release(release):
            continue
        if component == "model" and not _is_model_release(release):
            continue
        if RimeConfig.source() == "cnb":
            release = _cnb_release_detail(release)
        for asset in release.get("assets", []):
            if asset.get("name") == asset_name:
                candidates.append(_normalise_asset(component, release, asset))
    return sorted(candidates, key=_asset_sort_key, reverse=True)


def list_component_assets(component: str, limit: int = 8) -> list[Asset]:
    if component == "model":
        return [latest_asset("model")]

    asset_name = RimeConfig.scheme_asset() if component == "scheme" else RimeConfig.dict_asset()
    releases = list_releases()
    return _find_asset(releases, component, asset_name)[:limit]


def latest_asset(component: str, selected_tag: str = "", selected_name: str = "", releases: Optional[list[dict]] = None) -> Asset:
    asset_name = selected_name
    if component == "scheme":
        asset_name = selected_name or RimeConfig.scheme_asset()
        matches = _find_asset(releases if releases is not None else list_releases(), component, asset_name, selected_tag)
    elif component == "dict":
        asset_name = selected_name or RimeConfig.dict_asset()
        matches = _find_asset(releases if releases is not None else list_releases(), component, asset_name, selected_tag)
    elif component == "model":
        if RimeConfig.source() == "github":
            release, _headers = request_json(GITHUB_MODEL_API, source="github")
            matches = _find_asset([release], component, selected_name or MODEL_FILE, selected_tag or "LTS")
        else:
            matches = _find_asset(releases if releases is not None else list_releases(include_model=True), component, selected_name or MODEL_FILE, selected_tag or "model")
    else:
        raise WanxiangError(f"未知更新类型：{component}")

    if not matches:
        raise WanxiangError(f"未找到 {source_label()} 上的{component_label(component)}资源：{asset_name}")
    return matches[0]


def decode_zip_member_name(name: str) -> str:
    try:
        return name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def safe_target(base_dir: Path, member_name: str) -> Path:
    target = (base_dir / member_name).resolve()
    base = base_dir.resolve()
    if target != base and base not in target.parents:
        raise WanxiangError(f"压缩包包含不安全路径：{member_name}")
    return target


def download_asset(asset: Asset, log=None, progress=None) -> Path:
    if not asset.url:
        raise WanxiangError(f"{asset.name} 缺少下载地址")
    download_url = _download_url(asset.url)
    target = download_cache_path(asset)
    cache_dir = target.parent
    cache_dir.mkdir(parents=True, exist_ok=True)
    for old in cache_dir.glob("*.part"):
        try:
            if time.time() - old.stat().st_mtime > 30 * 86400:
                old.unlink()
        except OSError:
            pass
    if log:
        log(f"开始下载 {asset.name}")
    if log and download_url != asset.url:
        log(f"使用 GitHub 下载加速：{RimeConfig.github_download_accelerator_url()}")
    last_progress = -1
    for attempt in range(3):
        downloaded = target.stat().st_size if target.exists() else 0
        if not asset.size or downloaded > asset.size:
            downloaded = 0
        if progress:
            progress(downloaded, asset.size)
            last_progress = int(downloaded * 100 / asset.size) if asset.size else 0
        if asset.size and downloaded == asset.size:
            break
        headers = _download_headers(download_url, asset.url)
        if downloaded:
            headers["Range"] = f"bytes={downloaded}-"
            if log:
                log(f"续传 {asset.name}: 已有 {downloaded}/{asset.size} bytes")
        request = urllib.request.Request(download_url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                if downloaded:
                    if response.status == 206:
                        content_range = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", response.headers.get("Content-Range", ""))
                        valid_range = (
                            content_range
                            and int(content_range[1]) == downloaded
                            and int(content_range[2]) >= downloaded
                            and int(content_range[2]) < asset.size
                            and (content_range[3] == "*" or int(content_range[3]) == asset.size)
                        )
                        if not valid_range:
                            target.unlink(missing_ok=True)
                            raise WanxiangError(f"{asset.name} 续传响应范围不匹配，已清除分片")
                    elif response.status == 200:
                        if log:
                            log(f"服务器未提供续传，从头下载 {asset.name}")
                        downloaded = 0
                    else:
                        raise WanxiangError(f"{asset.name} 续传失败：HTTP {response.status}")
                elif response.status != 200:
                    raise WanxiangError(f"{asset.name} 下载失败：HTTP {response.status}")
                next_report = (downloaded * 100 // asset.size // 10 + 1) * 10 if downloaded and asset.size else 0
                with target.open("ab" if downloaded else "wb") as fh:
                    while True:
                        chunk = response.read(1024 * 256)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress and asset.size:
                            current_progress = min(100, int(downloaded * 100 / asset.size))
                            if current_progress != last_progress:
                                progress(downloaded, asset.size)
                                last_progress = current_progress
                        if log and asset.size:
                            percent = int(downloaded * 100 / asset.size)
                            if percent >= next_report:
                                log(f"下载进度 {asset.name}: {percent}% ({downloaded}/{asset.size} bytes)")
                                next_report = percent + 10
        except urllib.error.HTTPError as exc:
            raise WanxiangError(f"下载失败：HTTP {exc.code} {asset.name}") from exc
        except (urllib.error.URLError, ssl.SSLCertVerificationError) as exc:
            if _certificate_verification_failed(exc):
                raise WanxiangError(f"Python 证书验证失败：{getattr(exc, 'reason', exc)}；已保留分片") from exc
            if attempt == 2:
                raise WanxiangError(f"下载中断：{exc}；已保留分片，可重新运行继续下载") from exc
            if log:
                log(f"下载中断，正在重试 {asset.name}: {exc}")
            continue
        except (http.client.IncompleteRead, ConnectionError, TimeoutError, socket.timeout) as exc:
            if attempt == 2:
                raise WanxiangError(f"下载中断：{exc}；已保留分片，可重新运行继续下载") from exc
            if log:
                log(f"下载中断，正在重试 {asset.name}: {exc}")
            continue
        actual = target.stat().st_size
        if not asset.size or actual == asset.size:
            break
        if actual > asset.size:
            target.unlink()
            raise WanxiangError(f"{asset.name} 大小校验失败，期望 {asset.size}，实际 {actual}")
        if log and attempt < 2:
            log(f"下载提前结束，正在续传 {asset.name}: {actual}/{asset.size} bytes")
    actual = target.stat().st_size
    if asset.size and actual != asset.size:
        raise WanxiangError(f"{asset.name} 大小校验失败，期望 {asset.size}，实际 {actual}；已保留分片，可重新运行继续下载")
    if re.fullmatch(r"[0-9a-fA-F]{64}", asset.identity or ""):
        digest = hashlib.sha256()
        with target.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != asset.identity.lower():
            target.unlink()
            raise WanxiangError(f"{asset.name} SHA256 校验失败，已清除分片")
    if log:
        log(f"下载完成 {asset.name} ({actual} bytes)")
    return target


def extract_zip(zip_path: Path, temp_dir: Path, log=None) -> Path:
    extract_dir = temp_dir / zip_path.stem
    extract_dir.mkdir(parents=True, exist_ok=True)
    if log:
        log(f"开始解压 {zip_path.name}")
    with zipfile.ZipFile(zip_path) as zip_ref:
        for info in zip_ref.infolist():
            member_name = decode_zip_member_name(info.filename)
            if not member_name or member_name.endswith("/"):
                safe_target(extract_dir, member_name).mkdir(parents=True, exist_ok=True)
                continue
            target = safe_target(extract_dir, member_name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zip_ref.open(info) as source, target.open("wb") as destination:
                shutil.copyfileobj(source, destination)
    children = [path for path in extract_dir.iterdir() if path.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        result = children[0]
    else:
        result = extract_dir
    if log:
        log(f"解压完成 {zip_path.name}")
    return result


def ensure_exclude_file() -> Path:
    exclude_file = exclude_file_path()
    if not exclude_file.exists():
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        exclude_file.write_text(
            "\n".join(["# 排除文件本身（请勿删除）", *DEFAULT_EXCLUDES, ""]) ,
            encoding="utf-8",
        )
    return exclude_file


def read_excludes() -> set[str]:
    exclude_file = ensure_exclude_file()
    excludes = set(DEFAULT_EXCLUDES)
    for line in exclude_file.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            excludes.add(value)
    return excludes


def should_skip(relative_path: str, excludes: set[str], component: str) -> bool:
    normalised = relative_path.replace(os.sep, "/")
    if component == "scheme" and Path(normalised).name in SCHEME_SKIP_FILES:
        return True
    return normalised in excludes


def safe_existing_target(base_dir: Path, relative_path: str) -> Path:
    target = (base_dir / relative_path).resolve()
    base = base_dir.resolve()
    if target != base and base in target.parents:
        return target
    raise WanxiangError(f"历史文件记录包含不安全路径：{relative_path}")


def cleanup_backups(log=None) -> bool:
    backup_root = RimeConfig.setting_dir() / "UpdateBackups"
    if not backup_root.exists():
        return False
    if log:
        log(f"删除旧备份目录：{backup_root}")
    shutil.rmtree(backup_root)
    return True


def cleanup_previous_files(component: str, target_dir: Path, new_files: set[str], excludes: set[str], log=None) -> int:
    record = (
        load_copied_files()
        .get("profiles", {})
        .get(copied_files_profile_key(), {})
        .get("components", {})
        .get(component, {})
    )
    previous_files = set(record.get("files") or [])
    if not previous_files:
        if log:
            log(f"没有找到{component_label(component)}的上次复制清单，跳过旧文件清理")
        return 0

    previous_target = record.get("target_dir")
    if previous_target and Path(previous_target).expanduser().resolve() != target_dir.resolve():
        if log:
            log(f"{component_label(component)}历史目标目录变化，跳过旧目录清理：{previous_target}")
        return 0

    stale_files = previous_files - new_files
    if log:
        log(
            f"检查{component_label(component)}旧文件："
            f"上次 {len(previous_files)} 个，本次 {len(new_files)} 个，待清理 {len(stale_files)} 个"
        )
    if not stale_files:
        if log:
            log(f"{component_label(component)}没有需要删除的旧文件")
        return 0

    deleted = 0
    deleted_parents = []
    for relative_text in sorted(stale_files, reverse=True):
        if should_skip(relative_text, excludes, component):
            if log:
                log(f"跳过排除文件，不删除：{relative_text}")
            continue
        target = safe_existing_target(target_dir, relative_text)
        if target.exists() and target.is_file():
            target.unlink()
            deleted += 1
            deleted_parents.append(target.parent)
            if log:
                log(f"已删除上次更新遗留文件：{relative_text}")

    for parent in sorted(set(deleted_parents), key=lambda path: len(path.parts), reverse=True):
        current = parent
        while current != target_dir and target_dir.resolve() in current.resolve().parents:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    if log:
        log(f"{component_label(component)}旧文件清理完成，共删除 {deleted} 个文件")
    return deleted


def copy_tree(source_dir: Path, target_dir: Path, component: str, log=None) -> tuple[int, int]:
    target_dir.mkdir(parents=True, exist_ok=True)
    excludes = read_excludes() if component == "scheme" else set()
    source_files = []
    for source in source_dir.rglob("*"):
        if source.is_dir():
            continue
        relative = source.relative_to(source_dir)
        relative_text = relative.as_posix()
        if should_skip(relative_text, excludes, component):
            continue
        source_files.append((source, relative, relative_text))

    new_file_set = {relative_text for _source, _relative, relative_text in source_files}
    cleanup_previous_files(component, target_dir, new_file_set, excludes, log=log)

    copied = 0

    for source, relative, _relative_text in source_files:
        target = target_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1
        if log and copied % 20 == 0:
            log(f"已复制 {component_label(component)}文件 {copied} 个")

    save_copied_files(component, target_dir, list(new_file_set))
    return copied, 0


def install_asset(asset: Asset, log=None, progress=None) -> str:
    RimeConfig.setting_dir().mkdir(parents=True, exist_ok=True)
    cleanup_backups(log=log)
    with tempfile.TemporaryDirectory(prefix="wanxiang-alfred-") as tmp:
        temp_dir = Path(tmp)
        downloaded = download_asset(asset, log=log, progress=progress)

        if asset.component == "model":
            target = RimeConfig.setting_dir() / MODEL_FILE
            target.parent.mkdir(parents=True, exist_ok=True)
            if log:
                log(f"写入模型文件 {target}")
            cleanup_previous_files("model", RimeConfig.setting_dir(), {MODEL_FILE}, set(), log=log)
            shutil.copy2(downloaded, target)
            save_copied_files("model", RimeConfig.setting_dir(), [MODEL_FILE])
            save_record(asset)
            with suppress(OSError):
                downloaded.unlink()
            if log:
                log(f"模型记录已更新：{asset.tag} / {asset.name}")
            return f"模型已更新：{asset.name}"

        extracted = extract_zip(downloaded, temp_dir, log=log)
        target_dir = RimeConfig.setting_dir() if asset.component == "scheme" else RimeConfig.dict_dir()
        if log:
            log(f"开始写入 {component_label(asset.component)} 到 {target_dir}")
        copied, _ignored = copy_tree(extracted, target_dir, asset.component, log=log)
        save_record(asset)
        with suppress(OSError):
            downloaded.unlink()
        if log:
            log(f"{component_label(asset.component)}记录已更新：{asset.tag} / {asset.name}")
        return f"{component_label(asset.component)}已更新：{asset.name}（复制 {copied} 个文件）"


def deploy_rime(log=None) -> str:
    engine = RimeConfig.engine()
    if engine == "squirrel":
        executable = Path("/Library/Input Methods/Squirrel.app/Contents/MacOS/Squirrel")
        args = ["--reload"]
    elif engine == "cobra":
        executable = Path("/Library/Input Methods/Cobra.app/Contents/MacOS/Cobra")
        args = ["deploy"]
    elif engine in {"fcitx", "fcitx5"}:
        executable = Path("/Library/Input Methods/Fcitx5.app/Contents/bin/fcitx5-curl")
        args = ["/config/addon/rime/deploy", "-X", "POST", "-d", "{}"]
    else:
        raise WanxiangError(f"未知输入法引擎：{engine}")

    if not executable.exists():
        raise WanxiangError(f"找不到部署程序：{executable}")
    if not os.access(executable, os.X_OK):
        raise WanxiangError(f"部署程序不可执行：{executable}")

    if log:
        log(f"开始部署：{executable} {' '.join(args)}")
    try:
        result = subprocess.run(
            [str(executable), *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.SubprocessError as exc:
        raise WanxiangError(f"部署失败：{exc}") from exc

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise WanxiangError(f"部署失败：{detail or result.returncode}")
    if log:
        log("部署命令执行完成")
    return "已触发 RIME 重新部署"


def parse_command(command: str) -> tuple[str, str, str]:
    parts = command.split("@", 2)
    component = parts[0].strip()
    tag = parts[1].strip() if len(parts) > 1 else ""
    name = parts[2].strip() if len(parts) > 2 else ""
    return component, tag, name


def status_text(include_records: bool = False) -> str:
    text = (
        f"源：{source_label()}；方案：{RimeConfig.schema_label()}；"
        f"引擎：{RimeConfig.engine()}；目录：{RimeConfig.setting_dir()}"
    )
    if include_records:
        text = (
            f"{text}；记录文件：{records_path()}；复制清单：{copied_files_path()}；"
            f"排除文件：{exclude_file_path()}；{local_records_summary()}"
        )
    return text
