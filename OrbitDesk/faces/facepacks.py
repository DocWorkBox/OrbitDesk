"""Strict v8 face packages. Standard library only, with no dynamic imports from packs."""
from __future__ import annotations

import argparse
import base64
from binascii import crc32
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import islice
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tempfile
import unicodedata
import zipfile
import zlib

HERE = Path(__file__).absolute().parent
STOCK = HERE / "builtins"
STATES = ("idle", "thinking", "working", "waiting", "done", "interrupted")
LABELS = ("待机", "思考", "工作", "等待", "完成", "中断")
DELAYS = (
    (1240, 125, 610, 155, 100, 90, 95, 320),
    (260, 165, 220, 180, 290, 160, 190, 240),
    (120, 115, 115, 115, 120, 115, 115, 115),
    (510, 165, 155, 210, 420, 175, 140, 170),
    (155, 130, 125, 160, 180, 250, 380, 580),
    (620, 140, 225, 160, 640, 130, 250, 180),
)
SCHEMA = "orbitdesk.face.v1"
FILES = tuple(f"frames/{s}-{i}.png" for s in STATES for i in range(8))
CONTENTS = ("pack.json", *FILES)
PNG = b"\x89PNG\r\n\x1a\n"
HEADER = struct.pack(">IIBBBBB", 192, 490, 8, 2, 0, 0, 0)
RAW_SIZE = (192 * 3 + 1) * 490
MAX_PACK, MAX_PNG, MAX_META = 1536 * 1024, 96 * 1024, 1024
WATCH_FRAME, WATCH_TOTAL = 28 * 1024, 1024 * 1024
MAX_IMPORTED = 32
# Slot 3 is reserved for the transactional PNG cache, never a stock skin.
STOCK_SLOTS = {"orbit-v8":0,"amber-cat":1,"tidal-byte":2,"sprout-glow":4,"neon-fault":5,"code-rain":6,"luma-pupil":7,"prompt-cursor":8}
OLD_SPROUT = "a3cb230993eeac5c85c3487df084e2c4f44070a05e897118ec0b3c9b3026c56f"
SUFFIX = ".orbitface"


class Invalid(ValueError):
    """A message safe to return to the app, without imported strings or local paths."""


def need(condition, msg):
    if not condition:
        raise Invalid(msg)


def identifier(value):
    need(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{2,39}", value)
         and not re.fullmatch(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])", value),
         "表情包 ID 不符合规范")
    return value


def metadata(raw):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "清单字段重复")
        return obj
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise Invalid("清单必须是 UTF-8 JSON") from exc
    need(type(obj) is dict and set(obj) == {"schema", "id", "name", "author"}
         and obj["schema"] == SCHEMA, "清单格式不符合 orbitdesk.face.v1")
    identifier(obj["id"])
    for key in ("name", "author"):
        value = obj[key]
        need(type(value) is str and 1 <= len(value) <= 32 and value == value.strip()
             and all(c.isprintable() and c not in '<>\\/"&' and
                     not unicodedata.category(c).startswith("C") for c in value),
             "表情名和作者须各为 1 至 32 个可显示的字符，不能含脚本标记")
    return obj


def inflate(data, amount, flags=zlib.MAX_WBITS):
    stream = zlib.decompressobj(flags)
    try:
        result = stream.decompress(data, amount + 1)
    except zlib.error as exc:
        raise Invalid("压缩帧损坏") from exc
    need(len(result) == amount and stream.eof and not stream.unused_data
         and not stream.unconsumed_tail, "解压长度不符或存在额外数据")
    return result


def check_png(data):
    """Accept only RGB8, non-interlaced static PNG, exact size, no ancillary chunks."""
    need(data.startswith(PNG) and len(data) <= MAX_PNG, "帧不是有效 PNG 或超过 96 KiB")
    pos, count, compressed = 8, 0, bytearray()
    while pos + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + size
        count += 1
        need(count <= 64 and end + 4 <= len(data), "PNG 数据块异常")
        need(crc32(data[pos + 4:end]) == struct.unpack_from(">I", data, end)[0], "PNG 校验失败")
        body = data[pos + 8:end]
        pos = end + 4
        if count == 1:
            need(kind == b"IHDR" and body == HEADER, "必须是 192×490、8 位 RGB、无透明通道的非隔行 PNG")
        elif kind == b"IDAT":
            compressed.extend(body)
        elif kind == b"IEND":
            need(size == 0 and pos == len(data) and compressed, "PNG 结束块或尾部异常")
            scan = inflate(compressed, RAW_SIZE)
            need(max(scan[::577]) <= 4, "PNG 滤波参数异常")
            return
        else:
            raise Invalid("PNG 仅允许 IHDR、IDAT、IEND，去除附加信息和动画")
    raise Invalid("PNG 不完整")


def archive_items(blob):
    """Read a bounded ZIP without extract(), filename mapping or automatic decompression."""
    need(22 <= len(blob) <= MAX_PACK and blob[-22:-18] == b"PK\x05\x06", "表情包损坏、超过 1.5 MiB 或带 ZIP 注释")
    disk, root, count, total, size, offset, comment = struct.unpack_from("<4H2IH", blob, len(blob)-18)
    need((disk, root, count, total, comment) == (0, 0, 49, 49, 0)
         and offset + size == len(blob)-22 and size <= 8192, "需要清单和 48 张帧图，不接受额外条目")
    result, remaining, pos = {}, MAX_PACK, 0
    try:
        with zipfile.ZipFile(BytesIO(blob)) as z:
            entries = sorted(z.infolist(), key=lambda f: f.header_offset)
            need(len(entries) == 49 and z.start_dir == offset, "ZIP 目录异常")
            for f in entries:
                name = f.orig_filename
                need(name in CONTENTS and name == f.filename and name not in result, "包含未知、重复或不安全的路径")
                mode = stat.S_IFMT(f.external_attr >> 16)
                need(not f.extra and not f.comment and f.flag_bits in (0, 2048)
                     and f.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                     and mode in (0, stat.S_IFREG) and not (f.external_attr & 0x410),
                     "不接受链接、目录、加密、附加属性或不支持的 ZIP 编码")
                limit = MAX_META if name == "pack.json" else MAX_PNG
                need(0 < f.file_size <= min(limit, remaining) and 0 < f.compress_size <= limit + 1024,
                     "文件过大或为空")
                remaining -= f.file_size
                need(pos == f.header_offset and pos + 30 <= offset, "ZIP 条目偏移异常")
                sig, _, flags, method, _, _, crc, cs, fs, nl, xl = struct.unpack_from("<4s5H3I2H", blob, pos)
                pos += 30
                need((sig, flags, method, crc, cs, fs, xl) ==
                     (b"PK\x03\x04", f.flag_bits, f.compress_type, f.CRC, f.compress_size, f.file_size, 0)
                     and blob[pos:pos+nl] == name.encode("ascii"), "ZIP 本地头和目录不一致")
                pos += nl
                need(pos + cs <= offset, "ZIP 数据越界")
                data = blob[pos:pos+cs]
                pos += cs
                if method == zipfile.ZIP_DEFLATED:
                    data = inflate(data, fs, -15)
                need(len(data) == fs and crc32(data) == crc, "ZIP 长度或校验错误")
                result[name] = data
    except (zipfile.BadZipFile, UnicodeError, NotImplementedError, struct.error, EOFError) as exc:
        raise Invalid("无法读取 ZIP 目录") from exc
    need(pos == offset and set(result) == set(CONTENTS), "条目缺失或存在隐含数据")
    return result


def encode(meta, images):
    """Canonical, deterministic packaging of already checked files."""
    output = BytesIO()
    with zipfile.ZipFile(output, "w", allowZip64=False) as archive:
        archive.writestr(zipfile.ZipInfo("pack.json"), json.dumps(meta, ensure_ascii=False, sort_keys=True).encode())
        for name in FILES:
            archive.writestr(zipfile.ZipInfo(name), images[name])
    blob = output.getvalue()
    need(len(blob) <= MAX_PACK, "标准化后表情包超过 1.5 MiB")
    return blob


def local(path):
    """Reject UNC, device paths, ADS, parent traversal and existing reparse points."""
    path = Path(path)
    need(".." not in path.parts and not path.drive.startswith("\\\\") and
         not (path.drive and not path.is_absolute()), "请选择本机普通路径")
    path = path.absolute()
    need(not str(path).startswith(("//", "\\\\")), "不能使用网络或设备路径")
    for part in path.parts[1:]:
        need(":" not in part and part == part.rstrip(" .") and not Path(part).is_reserved(),
             "不能使用备用数据流或特殊路径")
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        need(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
             "不能通过链接或重解析点访问表情库")
    return path


def read(path, size=MAX_PACK):
    path = local(path)
    info = path.stat()
    need(stat.S_ISREG(info.st_mode) and info.st_size <= size, "文件过大或类型不正确")
    with path.open("rb") as f:
        buf = f.read(size+1)
    need(len(buf) == info.st_size and len(buf) <= size, "读取期间文件发生变化")
    return buf


def create(path, data):
    path = local(path)
    with path.open("xb") as f:
        f.write(data)


@dataclass(frozen=True)
class Pack:
    meta: dict
    images: dict
    stock: bool = False

    @classmethod
    def parse(cls, data, stock=False):
        items = archive_items(data)
        meta = metadata(items.pop("pack.json"))
        for image in items.values():
            check_png(image)
        return cls(meta, items, stock)

    def describe(self):
        sizes=[len(self.images[name]) for name in FILES]
        return {**self.meta, "builtin": self.stock, "sha256": sha256(encode(self.meta, self.images)).hexdigest(),
                "largest":max(sizes),"image_bytes":sum(sizes),
                "watch_ready":max(sizes)<=WATCH_FRAME and sum(sizes)<=WATCH_TOTAL}

    def urls(self, which=None):
        need(which is None or which in STATES, "未知状态")
        return {s: ["data:image/png;base64," + base64.b64encode(self.images[f"frames/{s}-{n}.png"]).decode()
                    for n in range(8)] for s in STATES if which is None or which == s}


def bundle(source):
    """Local design folder to a v1 ZIP. Never consume a script or a file outside the allowlist."""
    root = local(source)
    need({p.name for p in islice(root.iterdir(), 3)} == {"frames", "pack.json"}, "设计目录只能包含 pack.json 和 frames")
    folder = local(root / "frames")
    need({p.name for p in islice(folder.iterdir(), 49)} == {Path(f).name for f in FILES}, "frames 需要 48 张指定帧图")
    meta = metadata(read(root / "pack.json", MAX_META))
    images = {name: read(root / name, MAX_PNG) for name in FILES}
    return Pack.parse(encode(meta, images))


class Library:
    def __init__(self, root=None):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
        self.root = local(root or base / "OrbitDesk" / "faces")
        self.custom = local(self.root / "packs")
        self.selected = self.root / "selected.txt"

    def get(self, ident):
        name = identifier(ident) + SUFFIX
        base = local(STOCK / name)
        stock = base.exists()
        path = base if stock else self.custom / name
        pack = Pack.parse(read(path), stock)
        need(pack.meta["id"] == ident and path.name == name, "库 ID 与清单不一致")
        return pack

    def preference(self):
        """Read just the bounded local preference. Images still require full validation."""
        try:
            current=identifier(read(self.selected, 40).decode("ascii"))
            if current=="firefly-sprout" and (STOCK/"sprout-glow.orbitface").is_file():
                original=read(self.custom/(current+SUFFIX))
                if sha256(original).hexdigest()==OLD_SPROUT:return "sprout-glow"
            return current
        except (UnicodeError, Invalid, OSError):
            return None

    def catalog(self):
        packs, seen, skipped = [], set(), 0
        for root in (local(STOCK), local(self.custom)):
            if not root.exists():
                continue
            for path in sorted(islice(root.glob("*" + SUFFIX), MAX_IMPORTED + len(STOCK_SLOTS))):
                try:
                    need(path.stem not in seen, "重复 ID")
                    pack = self.get(path.stem)
                    item=pack.describe()
                    # Supersede only the exact archive from the former starter kit.
                    # Leave it on disk. A user-authored file with that id stays visible.
                    if (path.stem=="firefly-sprout" and "sprout-glow" in seen and
                            not pack.stock and item["sha256"]==OLD_SPROUT):
                        continue
                    packs.append(item)
                    seen.add(path.stem)
                except (Invalid, OSError):
                    skipped += 1
                if len(packs) >= MAX_IMPORTED + len(STOCK_SLOTS):
                    break
        need(packs, "没有通过验证的表情包")
        saved = self.preference()
        choice = saved if saved in seen else "orbit-v8"
        return {"selected": choice if choice in seen else packs[0]["id"], "packs": packs, "skipped": skipped}

    def install(self, source):
        pack = Pack.parse(read(source))
        dest = pack.meta["id"] + SUFFIX
        need(not local(STOCK / dest).exists(), "不能替换内置表情，请更换 ID")
        local(self.custom).mkdir(parents=True, exist_ok=True)
        need(not local(self.custom / dest).exists(), "同名表情已存在，请更换 ID")
        need(sum(1 for _ in islice(self.custom.glob("*" + SUFFIX), MAX_IMPORTED)) < MAX_IMPORTED, "表情库已满")
        create(self.custom / dest, encode(pack.meta, pack.images))
        return pack.describe()

    def choose(self, ident):
        pack = self.get(ident)
        local(self.root).mkdir(parents=True, exist_ok=True)
        local(self.selected)
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as tmp:
            tmp.write(ident.encode("ascii"))
        try:
            os.replace(tmp.name, self.selected)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return {"selected": ident, "pack": pack.describe(), "applied_to_device": False}

    def export(self, ident, output):
        pack = self.get(ident)
        dest = local(output)
        dest.mkdir(exist_ok=False)
        for name in FILES:
            create(dest / Path(name).name, pack.images[name])
        return {"exported": 48, "pack": pack.describe(), "signed": False}


def preview(*packs):
    template = (HERE / "preview.html").read_text(encoding="utf-8")
    data = {"states": STATES, "delays": DELAYS, "labels": LABELS,
            "packs": [{"name": p.meta["name"], "frames": p.urls()} for p in packs]}
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("__FACEPACK__", payload).encode("utf-8")


class CLI(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("命令参数错误，请查看 facepacks.py --help")


def run(argv):
    parser = CLI(prog="facepacks", description="OrbitDesk 离线表情包工具")
    parser.add_argument("--library", type=Path)
    subs = parser.add_subparsers(dest="cmd", required=True)
    for name in ("catalog", "prompt", "choose", "frames", "verify", "import", "export", "preview", "bundle", "copy", "gallery"):
        p = subs.add_parser(name)
        if name in ("choose", "frames", "export", "preview", "copy"):
            p.add_argument("id")
        if name in ("verify", "import", "bundle"):
            p.add_argument("source", type=Path)
        if name in ("export", "preview", "bundle", "copy", "gallery"):
            p.add_argument("output", type=Path)
        if name == "gallery":
            p.add_argument("ids", nargs="*")
        if name == "frames":
            p.add_argument("--state", choices=STATES)
    a = parser.parse_args(argv)
    lib = Library(a.library)
    if a.cmd == "prompt":
        return {"prompt": (HERE / "PROMPT.md").read_text(encoding="utf-8")}
    if a.cmd == "catalog":
        return lib.catalog()
    if a.cmd == "verify":
        return {"pack": Pack.parse(read(a.source)).describe()}
    if a.cmd == "import":
        return {"pack": lib.install(a.source)}
    if a.cmd == "choose":
        return lib.choose(a.id)
    if a.cmd == "export":
        return lib.export(a.id, a.output)
    if a.cmd == "gallery":
        ids = a.ids or [k for k in STOCK_SLOTS if (STOCK/(k+SUFFIX)).is_file()]
        need(1 <= len(ids) <= 8 and len(set(ids)) == len(ids), "每次可比较 1 至 8 款不同的表情")
        need(a.output.suffix.lower() == ".html", "预览输出必须为 HTML 文件")
        packs = [lib.get(ident) for ident in ids]
        create(a.output, preview(*packs))
        return {"packs": [p.describe() for p in packs]}
    pack = bundle(a.source) if a.cmd == "bundle" else lib.get(a.id)
    if a.cmd == "frames":
        return {"pack": pack.describe(), "states": STATES, "delays": DELAYS, "labels": LABELS,
                "frames": pack.urls(a.state)}
    if a.cmd == "preview":
        need(a.output.suffix.lower() == ".html", "预览输出必须为 HTML 文件")
        create(a.output, preview(pack))
    else:
        need(a.output.suffix.lower() == SUFFIX, "请使用 .orbitface 扩展名")
        create(a.output, encode(pack.meta, pack.images))
    return {"pack": pack.describe()}


def main(argv=None):
    try:
        result = {"ok": True, **run(argv)}
    except Invalid as exc:
        result = {"ok": False, "error": str(exc)}
    except OSError:
        result = {"ok": False, "error": "文件不存在、目标已存在或无法访问"}
    except (ValueError, OverflowError, RuntimeError):
        result = {"ok": False, "error": "表情数据格式无效"}
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
