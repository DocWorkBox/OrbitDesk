"""Stage only the audited login and transport modules from the pinned MIT wheel."""
from hashlib import sha256
from zipfile import ZipFile

MODULES = ("auth/account_region", "auth/qr", "auth/session", "crypto", "domains/base",
           "domains/daily_report", "domains/days", "errors", "paths", "region", "transport")
NAME = "mifit-0.4.1-py3-none-any.whl"
HASH = "a139794c34eef66c9c7324edd64ee71bd554cf1f3722e1f018d5f22231e6caa8"


def stage(cache, destination):
    file = cache / NAME
    if file.is_symlink() or file.resolve()!=file or sha256(file.read_bytes()).hexdigest() != HASH:
        raise ValueError("Unrecognized mifit SDK")
    target = destination / "mifit"
    if target.resolve() != target or target.exists():
        raise ValueError("Unexpected provider location")
    target.mkdir()
    # Replace the distribution's broad convenience imports with empty package
    # initializers. No MCP service, account CLI, exporters or health models.
    for folder in (target, target/"auth", target/"domains"):
        folder.mkdir(exist_ok=True)
        with (folder/"__init__.py").open("xb") as out:
            out.write(b"# MIT. See the shipped mifit license and third-party notices.\n")
    with ZipFile(file) as whl:
        for part in MODULES:
            with (target/(part+".py")).open("xb") as out:
                out.write(whl.read("mifit/"+part+".py"))
        for kind in ("LICENSE","THIRD_PARTY_NOTICES"):
            with (target/(kind+".txt")).open("xb") as out:
                out.write(whl.read("mifit-0.4.1.dist-info/licenses/"+kind))
