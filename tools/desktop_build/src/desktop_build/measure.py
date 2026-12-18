"""完成した .app の通常ファイルを、実行せずに調べる。"""

import hashlib
import os
import stat
import struct
from collections import defaultdict
from pathlib import Path
from typing import BinaryIO

ENGINE = Path("Contents/Resources/engine")
INTERNAL = ENGINE / "_internal"
GROUPS = ("Claude", "Codex", "Engine・依存", "Web", "その他")
CPU = {0x0100000C: "arm64", 0x01000007: "x86_64", 7: "i386", 12: "arm"}


def category(path: Path) -> str:
    if not path.is_relative_to(ENGINE):
        return "その他"
    if path.is_relative_to(INTERNAL / "tansaku/entrypoints/server/web"):
        return "Web"
    if path.is_relative_to(INTERNAL / "licenses/codex"):
        return "Codex"
    if path.is_relative_to(INTERNAL):
        package = path.relative_to(INTERNAL).parts[0]
        if package.endswith(".dist-info"):
            package = package.partition("-")[0]
        if package == "claude_agent_sdk":
            return "Claude"
        if package in ("openai_codex", "openai_codex_cli_bin", "codex_cli_bin"):
            return "Codex"
    return "Engine・依存"


def architectures(stream: BinaryIO) -> list[str]:
    """Mach-O の先頭、または Universal の全エントリから CPU 種別を読む。"""
    header = stream.read(8)
    if len(header) < 8:
        return []
    for order in ("<", ">"):
        magic, value = struct.unpack(order + "II", header)
        if magic in (0xFEEDFACE, 0xFEEDFACF):
            return [CPU.get(value, hex(value))]
        if magic in (0xCAFEBABE, 0xCAFEBABF):
            width = 20 if magic == 0xCAFEBABE else 32
            result = []
            for _ in range(value):
                entry = stream.read(width)
                if len(entry) != width:
                    return ["判別不能"]
                cpu = struct.unpack_from(order + "I", entry)[0]
                result.append(CPU.get(cpu, hex(cpu)))
            return result
    return []


def mib(size: int) -> str:
    return f"{size / 2**20:.2f} MiB"


def inventory(app: Path, details: list[str]) -> list[tuple[Path, os.stat_result]]:
    files = []
    # scandir での読み取り失敗も伝え、部分的な合計を出さない。
    pending = [app]
    while pending:
        directory = pending.pop()
        for file in sorted(directory.iterdir()):
            path = file.relative_to(app)
            info = file.lstat()
            if stat.S_ISLNK(info.st_mode):
                details.append(f"シンボリックリンク {path} -> {file.readlink()}")
            elif stat.S_ISDIR(info.st_mode):
                pending.append(file)
            elif stat.S_ISREG(info.st_mode):
                files.append((path, info))

    if not files:
        raise ValueError(f"通常ファイルがありません：{app}")
    return sorted(files)


def measure(app: Path, arch: str) -> str:
    if app.suffix != ".app" or app.is_symlink() or not app.is_dir():
        raise ValueError(f".app ディレクトリを指定してください：{app}")

    totals = dict.fromkeys(GROUPS, 0)
    seen: dict[tuple[int, int], Path] = {}
    copies: dict[tuple[int, bytes], list[Path]] = defaultdict(list)
    packages = dict.fromkeys(("codex_cli_bin", "claude_agent_sdk"), 0)
    arrow = 0
    sizes = []
    details = []
    for path, info in inventory(app, details):
        key = (info.st_dev, info.st_ino)
        if key in seen:
            details.append(f"ハードリンク {path} -> {seen[key]}")
            continue
        seen[key] = path
        size = info.st_size
        totals[category(path)] += size
        sizes.append((size, path))
        for package in packages:
            if path.is_relative_to(INTERNAL / package):
                packages[package] += size
        if path.is_relative_to(ENGINE) and any(
            name in path.as_posix().lower() for name in ("pyarrow", "libarrow", "libparquet")
        ):
            arrow += size
        with (app / path).open("rb") as stream:
            cpus = architectures(stream)
            if cpus:
                label = "Mach-O" if set(cpus) == {arch} else "対象外"
                details.append(f"{label} {','.join(cpus)} {path}")
            if size:
                stream.seek(0)
                digest = hashlib.file_digest(stream, "sha256").digest()
                copies[size, digest].append(path)

    lines = [f"{app} / 対象 {arch}", f"展開合計 {mib(sum(totals.values()))}"]
    lines.extend(f"{name} {mib(size)}" for name, size in totals.items())
    lines.extend(f"内数 {name} {mib(size)}" for name, size in packages.items())
    lines.append(f"内数 Arrow（名前一致） {mib(arrow)}")
    lines.append(f"通常ファイル {len(seen)} 件 / {sum(totals.values())} bytes")
    lines.append("大きい順（上位 20 件）")
    largest = sorted(sizes, key=lambda item: (-item[0], item[1]))
    lines.extend(f"{mib(size)} {category(path)} {path}" for size, path in largest[:20])
    for (size, _), paths in copies.items():
        if len(paths) > 1:
            lines.append(f"同一内容 {mib(size)} × {len(paths)} " + " / ".join(map(str, paths)))
    return "\n".join(lines + details)
