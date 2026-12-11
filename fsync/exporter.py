#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fsync.exporter —— 从 Lark/飞书桌面客户端缓存导出个人自定义表情。

原理：桌面客户端把每个账号的表情原图缓存到
  ~/Library/Application Support/LarkShell/sdk_storage/<account_hash>/resources/stickers/
文件名即服务端 resource key（形如 xxxg.gif）。这里只读取和复制，不改客户端数据。
"""
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

LARK_STORAGE = Path.home() / "Library/Application Support/LarkShell/sdk_storage"

MAGIC = [
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"RIFF", ".webp"),  # 需再确认 WEBP
]


def sniff_ext(path: Path, fallback: str = ".bin") -> str:
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
    except OSError:
        return fallback
    for magic, ext in MAGIC:
        if head.startswith(magic):
            if ext == ".webp" and head[8:12] != b"WEBP":
                continue
            return ext
    return fallback


def image_size(path: Path):
    """返回 (w, h)，仅解析常见格式头部，失败返回 None。"""
    try:
        with path.open("rb") as fh:
            head = fh.read(64)
            ext = sniff_ext(path)
            if ext == ".png":
                fh.seek(16)
                w = int.from_bytes(fh.read(4), "big")
                h = int.from_bytes(fh.read(4), "big")
                return w, h
            if ext == ".gif":
                w = int.from_bytes(head[6:8], "little")
                h = int.from_bytes(head[8:10], "little")
                return w, h
            if ext == ".jpg":
                fh.seek(2)
                while True:
                    marker = fh.read(2)
                    if len(marker) < 2:
                        return None
                    if marker[0] != 0xFF:
                        continue
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3):
                        fh.read(3)
                        h = int.from_bytes(fh.read(2), "big")
                        w = int.from_bytes(fh.read(2), "big")
                        return w, h
                    seg_len = int.from_bytes(fh.read(2), "big")
                    fh.seek(seg_len - 2, 1)
    except Exception:
        return None
    return None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def accounts():
    if not LARK_STORAGE.exists():
        return []
    out = []
    for d in sorted(LARK_STORAGE.iterdir()):
        if not d.is_dir():
            continue
        stickers = d / "resources/stickers"
        if not stickers.exists():
            continue
        files = [p for p in stickers.iterdir() if p.is_file()]
        if not files:
            continue
        packs = []
        packs_dir = d / "sticker_sets"
        if packs_dir.exists():
            for pack in sorted(packs_dir.iterdir()):
                if pack.is_dir():
                    cfg = pack / "config.json"
                    n = 0
                    if cfg.exists():
                        try:
                            n = len(json.loads(cfg.read_text())["stickers"])
                        except Exception:
                            n = 0
                    packs.append({"id": pack.name, "stickers": n})
        total = sum(p.stat().st_size for p in files)
        newest = max(p.stat().st_mtime for p in files)
        out.append({
            "hash": d.name,
            "path": str(d),
            "sticker_files": len(files),
            "size_mb": round(total / 1024 / 1024, 1),
            "packs": packs,
            "last_modified": datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M"),
        })
    return out


def cmd_list(_args):
    rows = accounts()
    if not rows:
        print("没有找到带表情缓存的账号（macOS 路径: ~/Library/Application Support/LarkShell/sdk_storage）")
        return 1
    print(f"{'账号标识':<34}{'个人表情':>8}{'大小':>9}{'表情包':>7}  最近缓存时间")
    for r in rows:
        print(f"{r['hash']:<34}{r['sticker_files']:>8}{r['size_mb']:>8}M"
              f"{len(r['packs']):>7}  {r['last_modified']}")
    return 0


def cmd_export(args):
    rows = {r["hash"]: r for r in accounts()}
    target = None
    for h, r in rows.items():
        if h.startswith(args.account):
            target = r
            break
    if target is None:
        print(f"找不到账号 {args.account}，先运行 list 查看可用账号", file=sys.stderr)
        return 2

    src = Path(target["path"]) / "resources/stickers"
    out_root = Path(args.out).expanduser().resolve() / target["hash"][:8]
    img_dir = out_root / "stickers"
    img_dir.mkdir(parents=True, exist_ok=True)

    seen = {}
    items = []
    dup = 0
    bad = 0
    files = sorted(src.iterdir(), key=lambda p: (p.stat().st_mtime, p.name))
    for idx, p in enumerate(files, start=1):
        if not p.is_file():
            continue
        ext = sniff_ext(p)
        if ext == ".bin":
            bad += 1
            continue
        digest = sha256(p)
        if digest in seen:
            dup += 1
            continue
        seen[digest] = True
        w, h = image_size(p) or (0, 0)
        name = f"{idx:04d}_{p.stem}{ext}"
        shutil.copy2(p, img_dir / name)
        items.append({
            "index": idx,
            "file": f"stickers/{name}",
            "source_key": p.name,
            "ext": ext,
            "width": w,
            "height": h,
            "bytes": p.stat().st_size,
            "sha256": digest,
            "mtime": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
        })

    manifest = {
        "source_account_hash": target["hash"],
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "exported_count": len(items),
        "duplicate_skipped": dup,
        "unreadable_skipped": bad,
        "packs": target["packs"],
        "stickers": items,
    }
    (out_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    cards = "\n".join(
        f'<figure><img src="{it["file"]}" loading="lazy"><figcaption>{it["index"]}'
        f'<br>{it["ext"][1:]} {it["width"]}×{it["height"]}</figcaption></figure>'
        for it in items)
    html = f"""<!doctype html><meta charset="utf-8"><title>飞书表情导出预览</title>
<style>body{{font-family:-apple-system,sans-serif;background:#f6f7f9;margin:24px}}
h1{{font-size:18px}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:12px}}
figure{{margin:0;background:#fff;border-radius:10px;padding:8px;text-align:center;box-shadow:0 1px 3px #0001}}
img{{width:100%;height:88px;object-fit:contain}} figcaption{{font-size:11px;color:#888;margin-top:4px}}</style>
<h1>共 {len(items)} 张 · 去重跳过 {dup} · 无法识别 {bad}</h1><div class="grid">{cards}</div>"""
    (out_root / "preview.html").write_text(html, encoding="utf-8")

    print(f"已导出 {len(items)} 张到 {img_dir}")
    print(f"去重跳过 {dup} 张，无法识别 {bad} 张")
    print(f"清单: {out_root / 'manifest.json'}")
    print(f"预览: {out_root / 'preview.html'}")
    return 0
