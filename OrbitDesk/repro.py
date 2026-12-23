"""Stable archive metadata and filtering external build-only launchers."""
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED


def write_member(archive, name, content, *, compression=ZIP_DEFLATED):
    if any(c in name for c in "\\:\x00") or any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError("invalid package entry")
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 0
    info.external_attr = 0x20
    archive.writestr(info, content, compress_type=compression, compresslevel=6 if compression == ZIP_DEFLATED else None)


def prepare_payload(root):
    # Only touch the staged copy. PyInstaller includes numpy's full pip RECORD
    # including hashes for two venv launchers that do not ship in this bundle.
    runtime = root / "engine/_internal"
    record = runtime / "numpy-2.4.2.dist-info/RECORD"
    library = runtime / "base_library.zip"
    for path in (library, record):
        if path.resolve() != path.absolute() or not path.is_file():
            raise ValueError("missing or indirect build artifact")
    omitted = {b"../../Scripts/f2py.exe", b"../../Scripts/numpy-config.exe"}
    rows = record.read_bytes().splitlines(keepends=True)
    kept = [row for row in rows if row.partition(b",")[0] not in omitted]
    if len(kept) != len(rows):
        record.write_bytes(b"".join(kept))
    # Module bytes are never rewritten, only the order and ZIP metadata.
    buf = BytesIO()
    with ZipFile(library) as src, ZipFile(buf, "w") as dst:
        if len(src.namelist()) != len(set(src.namelist())):
            raise ValueError("duplicate base library module")
        for name in sorted(src.namelist()):
            write_member(dst, name, src.read(name), compression=ZIP_STORED)
    library.write_bytes(buf.getvalue())
