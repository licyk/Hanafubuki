#!/usr/bin/env python3
"""生成 Hanafubuki GitHub Release 的说明 Markdown。

数据来自分发仓库里的 versions.json（支持 Hugging Face / ModelScope 源，
也支持本地文件）。只使用 Python 标准库。

用法示例：
    # 最新版本，直接打印到控制台
    python .github/scripts/generate-release-notes.py

    # 指定版本，写入文件
    python .github/scripts/generate-release-notes.py 0.4.63 -o release-notes.md
    python .github/scripts/generate-release-notes.py v0.4.63 --output release-notes.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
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

CHANGELOG_PLACEHOLDER = "<!-- 在此填写本次更新的内容 -->"

# (platform, arch) -> 展示用的平台分组标题与顺序
PLATFORM_GROUPS = (
    (("windows", "x86_64"), "Windows（x86_64）"),
    (("macos", "aarch64"), "macOS（Apple Silicon / arm64）"),
    (("macos", "x86_64"), "macOS（Intel / x86_64）"),
    (("linux", "x86_64"), "Linux（x86_64）"),
    (("linux", "aarch64"), "Linux（arm64 / aarch64）"),
)

# kind -> 中文说明，用于区分同一平台的多种安装包格式
KIND_LABELS = {
    "nsis": "安装版（NSIS，setup.exe，推荐）",
    "msi": "安装版（MSI）",
    "portable-zip": "便携版（ZIP 压缩包，解压即用）",
    "dmg": "安装镜像（DMG）",
    "app-tar-gz": "应用压缩包（.app.tar.gz）",
    "appimage": "AppImage（通用可执行格式）",
    "deb": "DEB 安装包（Debian / Ubuntu）",
    "rpm": "RPM 安装包（Fedora / RHEL）",
}


@dataclass(frozen=True)
class Artifact:
    platform: str
    arch: str
    kind: str
    filename: str
    size: int | None
    hf_url: str
    ms_url: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "version",
        nargs="?",
        help="要生成的版本号，支持 v0.4.63 或 0.4.63；不指定时默认最新版本",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="输出 Markdown 文件的路径；不指定时输出到控制台",
    )
    parser.add_argument(
        "--versions-file",
        type=Path,
        help="直接读取本地 versions.json 文件（优先于 --versions-url 和远程拉取）",
    )
    parser.add_argument(
        "--versions-url",
        default=os.environ.get("HANAFUBUKI_VERSIONS_URL", HF_VERSIONS_URL),
        help="拉取 versions.json 的 URL，默认使用 Hugging Face，失败会自动尝试 ModelScope",
    )
    parser.add_argument(
        "--fallback-versions-url",
        default=os.environ.get("HANAFUBUKI_FALLBACK_VERSIONS_URL", MS_VERSIONS_URL),
        help="主 URL 拉取失败时的备用 versions.json URL，默认使用 ModelScope",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="网络请求超时时间（秒），默认 30",
    )
    parser.add_argument(
        "--print-version",
        action="store_true",
        help="只打印解析出的版本号（不带 v 前缀），便于工作流后续步骤使用",
    )
    parser.add_argument(
        "--existing-notes",
        type=Path,
        help="已有的 Release 说明文件路径：若其中「更新内容」已有实际文字，则保留原有内容",
    )
    return parser.parse_args()


def extract_changelog(existing_text: str) -> str | None:
    """从旧说明里取出「## 更新内容」到下一个二级标题之间的正文；无实际内容时返回 None。"""
    lines = existing_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == "## 更新内容":
            start = index + 1
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    body = "\n".join(lines[start:end]).strip()
    without_comments = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).strip()
    if not without_comments:
        return None
    return body


def fetch_json(url: str, timeout: float) -> dict:
    request = Request(url, headers={"User-Agent": "hanafubuki-release-notes/1.0"})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{url} 返回的内容不是有效的 JSON：{error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"{url} 返回的 JSON 顶层不是对象")
    return data


def load_versions_data(args: argparse.Namespace) -> tuple[dict, str]:
    if args.versions_file is not None:
        data = json.loads(args.versions_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{args.versions_file} 的 JSON 顶层不是对象")
        return data, str(args.versions_file)

    urls = [args.versions_url]
    if args.fallback_versions_url and args.fallback_versions_url != args.versions_url:
        urls.append(args.fallback_versions_url)

    last_error: Exception | None = None
    for url in urls:
        try:
            return fetch_json(url, args.timeout), url
        except (HTTPError, URLError, TimeoutError, ValueError, OSError) as error:
            print(f"提示：从 {url} 获取 versions.json 失败（{error}），尝试备用源…", file=sys.stderr)
            last_error = error
    raise RuntimeError(f"无法获取 versions.json，最后一个错误：{last_error}")


def normalize_version(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:]
    if not cleaned:
        raise ValueError(f"无效的版本号：{value!r}")
    return cleaned


def semver_key(version: str) -> tuple:
    """按语义化版本排序（正式版排在同号预发布版之后）。"""
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-(.+))?(?:\+.*)?$", version)
    if match is None:
        return (0, 0, 0, 0, version)
    major, minor, patch = (int(match.group(i)) for i in (1, 2, 3))
    pre = match.group(4)
    return (1, major, minor, patch, (1, "") if pre is None else (0, pre))


def select_release(data: dict, requested_version: str | None) -> tuple[str, list[dict]]:
    versions = data.get("versions")
    if not isinstance(versions, list) or not versions:
        raise ValueError("versions.json 中没有可用的 versions 列表")

    entries = [item for item in versions if isinstance(item, dict) and item.get("version")]
    if not entries:
        raise ValueError("versions.json 的 versions 列表中没有包含 version 字段的条目")

    if requested_version is not None:
        wanted = normalize_version(requested_version)
        matched = next((item for item in entries if item["version"] == wanted), None)
        if matched is None:
            available = ", ".join(sorted((str(item["version"]) for item in entries), key=semver_key, reverse=True)[:10])
            raise ValueError(f"找不到版本 {wanted} 的发布信息。最近可用版本：{available}")
        version = str(matched["version"])
        artifacts = matched.get("artifacts", [])
    else:
        latest = max(entries, key=lambda item: semver_key(str(item["version"])))
        version = str(latest["version"])
        artifacts = latest.get("artifacts", [])

    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError(f"版本 {version} 没有任何安装包（artifacts 为空）")
    return version, artifacts


def repo_path_of(version: str, artifact: dict) -> str:
    platform = artifact["platform"]
    arch = artifact["arch"]
    filename = artifact["filename"]
    return f"hanafubuki/releases/{version}/{platform}/{arch}/{filename}"


def download_urls(version: str, artifact: dict) -> tuple[str, str]:
    path = repo_path_of(version, artifact)
    encoded_path = "/".join(quote(part, safe="") for part in path.split("/"))
    hf_url = artifact.get("url")
    if not (isinstance(hf_url, str) and hf_url.startswith("https://huggingface.co/")):
        hf_url = f"{HF_DOWNLOAD_BASE}/{encoded_path}"
    ms_url = f"{MS_DOWNLOAD_BASE}/{encoded_path}"
    return hf_url, ms_url


def build_artifacts(version: str, raw_artifacts: list[dict]) -> list[Artifact]:
    result = []
    for item in raw_artifacts:
        if not isinstance(item, dict):
            continue
        missing = [key for key in ("platform", "arch", "kind", "filename") if not item.get(key)]
        if missing:
            print(f"跳过缺少字段 {missing} 的安装包记录", file=sys.stderr)
            continue
        hf_url, ms_url = download_urls(version, item)
        size = item.get("size")
        result.append(
            Artifact(
                platform=str(item["platform"]),
                arch=str(item["arch"]),
                kind=str(item["kind"]),
                filename=str(item["filename"]),
                size=size if isinstance(size, int) and size > 0 else None,
                hf_url=hf_url,
                ms_url=ms_url,
            )
        )
    return result


def kind_sort_key(kind: str) -> tuple[int, str]:
    order = list(KIND_LABELS)
    return (order.index(kind) if kind in order else len(order), kind)


def format_size(size: int | None) -> str:
    if size is None:
        return ""
    mib = size / (1024 * 1024)
    return f"{mib:.1f} MB"


def group_artifacts(artifacts: list[Artifact]) -> list[tuple[str, list[Artifact]]]:
    known = dict(PLATFORM_GROUPS)
    groups: list[tuple[str, list[Artifact]]] = []
    seen_keys = set()

    for (platform, arch), title in PLATFORM_GROUPS:
        items = [a for a in artifacts if (a.platform, a.arch) == (platform, arch)]
        items.sort(key=lambda a: kind_sort_key(a.kind))
        if items:
            groups.append((title, items))
            seen_keys.add((platform, arch))

    extra_keys = sorted({(a.platform, a.arch) for a in artifacts} - seen_keys)
    for key in extra_keys:
        items = sorted(
            [a for a in artifacts if (a.platform, a.arch) == key],
            key=lambda a: kind_sort_key(a.kind),
        )
        label = known.get(key, f"{key[0]}（{key[1]}）")
        groups.append((label, items))
    return groups


def render_markdown(version: str, artifacts: list[Artifact], changelog: str | None = None) -> str:
    tag = f"v{version}"
    lines = [
        f"# Hanafubuki {tag}",
        "",
        "## 更新内容",
        "",
        changelog if changelog else CHANGELOG_PLACEHOLDER,
        "",
        "## 下载安装",
        "",
        "每个安装包提供 **Hugging Face** 和 **ModelScope** 两个下载源。",
        "如果其中一个下载较慢或失败，请换用另一个源下载。",
        "",
    ]

    for title, items in group_artifacts(artifacts):
        lines.extend([f"### {title}", ""])
        for artifact in items:
            kind_label = KIND_LABELS.get(artifact.kind, artifact.kind)
            size_label = format_size(artifact.size)
            header = f"- **{kind_label}**（`{artifact.filename}`）"
            if size_label:
                header += f" — {size_label}"
            lines.extend(
                [
                    header,
                    f"  - [Hugging Face 下载]({artifact.hf_url})",
                    f"  - [ModelScope 下载]({artifact.ms_url})",
                ]
            )
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    try:
        data, source = load_versions_data(args)
        version, raw_artifacts = select_release(data, args.version)
        artifacts = build_artifacts(version, raw_artifacts)
        if not artifacts:
            raise ValueError(f"版本 {version} 没有可识别的安装包")
        changelog = None
        if args.existing_notes is not None and args.existing_notes.is_file():
            changelog = extract_changelog(args.existing_notes.read_text(encoding="utf-8"))
        markdown = render_markdown(version, artifacts, changelog)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"生成 Release 说明失败：{error}", file=sys.stderr)
        return 1

    if args.print_version:
        print(version)
        return 0

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8")
        print(f"已生成 {args.output}（版本 v{version}，来源：{source}，{len(artifacts)} 个安装包）", file=sys.stderr)
    else:
        sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
