#!/usr/bin/env python3
"""下载指定版本的全部 Hanafubuki 安装包（仅标准库）。

优先从 Hugging Face 下载，失败后自动回退 ModelScope。
下载结果与 versions.json 清单中的文件名、大小一致。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

HF_VERSIONS_URL = (
    "https://huggingface.co/licyk/sd-webui-all-in-one/resolve/main/hanafubuki/versions.json"
)
MS_VERSIONS_URL = (
    "https://modelscope.cn/models/licyks/sd-webui-all-in-one/resolve/master/hanafubuki/versions.json"
)
HF_DOWNLOAD_BASE = "https://huggingface.co/licyk/sd-webui-all-in-one/resolve/main"
MS_DOWNLOAD_BASE = "https://modelscope.cn/models/licyks/sd-webui-all-in-one/resolve/master"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="版本号，支持 v0.4.63 或 0.4.63")
    parser.add_argument("directory", type=Path, help="安装包保存目录")
    parser.add_argument("--versions-file", type=Path, help="可选：本地 versions.json")
    parser.add_argument("--versions-url", default=HF_VERSIONS_URL)
    parser.add_argument("--fallback-versions-url", default=MS_VERSIONS_URL)
    parser.add_argument("--timeout", type=float, default=60.0, help="单个请求超时秒数")
    parser.add_argument("--retries", type=int, default=2, help="每个下载源的重试次数")
    return parser.parse_args()


def fetch_json(url: str, timeout: float) -> dict:
    request = Request(url, headers={"User-Agent": "hanafubuki-package-downloader/1.0"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def load_catalog(args: argparse.Namespace) -> dict:
    if args.versions_file is not None:
        return json.loads(args.versions_file.read_text(encoding="utf-8"))
    urls = [args.versions_url]
    if args.fallback_versions_url and args.fallback_versions_url != args.versions_url:
        urls.append(args.fallback_versions_url)
    last_error: Exception | None = None
    for url in urls:
        try:
            return fetch_json(url, args.timeout)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            print(f"获取 versions.json 失败（{url}）：{error}，尝试备用源…", file=sys.stderr)
            last_error = error
    raise RuntimeError(f"无法获取 versions.json：{last_error}")


def normalize_version(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:]
    return cleaned


def package_urls(version: str, item: dict) -> list[tuple[str, str]]:
    platform, arch, filename = item["platform"], item["arch"], item["filename"]
    path = f"hanafubuki/releases/{version}/{platform}/{arch}/{filename}"
    encoded = "/".join(quote(part, safe="") for part in path.split("/"))
    urls = []
    hf_url = item.get("url")
    if isinstance(hf_url, str) and hf_url.startswith("https://"):
        urls.append(("Hugging Face", hf_url))
    else:
        urls.append(("Hugging Face", f"{HF_DOWNLOAD_BASE}/{encoded}"))
    urls.append(("ModelScope", f"{MS_DOWNLOAD_BASE}/{encoded}"))
    return urls


def download_file(url: str, target: Path, expected_size: int | None, timeout: float) -> None:
    request = Request(url, headers={"User-Agent": "hanafubuki-package-downloader/1.0"})
    with urlopen(request, timeout=timeout) as response, tempfile.NamedTemporaryFile(
        dir=target.parent, delete=False
    ) as temporary:
        temp_path = Path(temporary.name)
        size = 0
        sha256 = hashlib.sha256()
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            sha256.update(chunk)
            temporary.write(chunk)
    try:
        if expected_size is not None and size != expected_size:
            raise ValueError(f"下载大小不符（期望 {expected_size} 字节，实际 {size} 字节）")
        temp_path.replace(target)
    finally:
        temp_path.unlink(missing_ok=True)


def fetch_package(item: dict, version: str, out_dir: Path, args: argparse.Namespace) -> None:
    filename = item["filename"]
    target = out_dir / filename
    expected_size = item.get("size")
    expected_size = expected_size if isinstance(expected_size, int) and expected_size > 0 else None

    if target.is_file() and (expected_size is None or target.stat().st_size == expected_size):
        print(f"已存在，跳过：{filename}")
        return

    for provider, url in package_urls(version, item):
        for attempt in range(1, args.retries + 2):
            try:
                print(f"下载 [{provider}] 第 {attempt} 次尝试：{filename}", flush=True)
                download_file(url, target, expected_size, args.timeout)
                print(f"下载完成：{filename}（来自 {provider}）")
                return
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
                print(f"下载失败（{provider}，第 {attempt} 次）：{error}", file=sys.stderr)
                if attempt <= args.retries:
                    time.sleep(min(2 * attempt, 10))
    raise RuntimeError(f"安装包 {filename} 在 Hugging Face 和 ModelScope 上均下载失败")


def main() -> int:
    args = parse_args()
    version = normalize_version(args.version)
    try:
        data = load_catalog(args)
        versions = data.get("versions", [])
        entry = next((v for v in versions if isinstance(v, dict) and v.get("version") == version), None)
        if entry is None:
            raise ValueError(f"versions.json 中不存在版本 {version}")
        packages = entry.get("artifacts", [])
        # 只上传安装包，排除 .sig 签名文件（如有单独条目）
        packages = [
            item for item in packages
            if isinstance(item, dict) and item.get("filename") and not str(item["filename"]).endswith(".sig")
        ]
        if not packages:
            raise ValueError(f"版本 {version} 没有可下载的安装包")

        args.directory.mkdir(parents=True, exist_ok=True)
        for item in packages:
            fetch_package(item, version, args.directory, args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"下载安装包失败：{error}", file=sys.stderr)
        return 1

    print(f"共 {len(packages)} 个安装包已就绪：{args.directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
