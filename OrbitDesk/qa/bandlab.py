"""Create an offline regression kit from the pinned RPK files, then verify in isolation."""

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from OrbitDesk.qa import replay, soak
from OrbitDesk.band.test_pending import items
from OrbitDesk.band.test_health import ack


ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / 'outputs' / 'OrbitDesk-BandLab-1.9.zip'
GROUPS = {
    'qa': ('soak.cjs', 'soak.py', 'test_soak.py', 'replay.py', 'test_replay.py', 'SOAK.md'),
    'band': ('__init__.py', 'wire.py', 'link.py', 'theme.py', 'power.py', 'recovery.py', 'health.py',
             'incidents.py', 'test_health.py', 'test_incidents.py', 'test_pending.py', 'test_refresh.py'),
    'faces': ('facepacks.py',),
    '': ('__init__.py', 'checkfaces.py', 'receipts.py')
}


def sample():
    rows = [dict(r, monotonic_ms=r['ms']) for r in items()] + [
        dict(ack(event='show', phase=2, ok=0, frames=0, light='pending', seq=1, ms=0), monotonic_ms=27000),
        dict(ack(event='light', phase=2, ok=1, frames=1, seq=2, ms=40), monotonic_ms=27040),
        dict(ack(phase=2, ok=2, frames=18, seq=3, ms=2800), monotonic_ms=29800)]
    for row in rows:
        row.pop('state', None)
    return rows


def asset_name(build):
    # The active build keeps the stable filename used by the desktop package.
    return 'OrbitDesk/band/assets/' + ('OrbitPet-V1.rpk' if build==19 else f'orbitpet-v{build}.rpk')


def build():
    files = {}
    for group, names in GROUPS.items():
        for name in names:
            path = ROOT / 'OrbitDesk' / group / name
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT / 'OrbitDesk'):
                raise ValueError(name)
            files[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    results = []
    for v in sorted(soak.PINS):
        data = soak.current(v)
        results.append(soak.evaluate(v, data))
        files[asset_name(v)] = data
    rows = sample()
    files['example.jsonl'] = ''.join(json.dumps(r, separators=(',', ':'))+'\n' for r in rows).encode()
    files['history.json'] = json.dumps(replay.evaluate(rows, history=True), indent=2, sort_keys=True).encode()
    files['README.md'] = files['OrbitDesk/qa/SOAK.md']
    files['simulation.json'] = json.dumps(results, indent=2, sort_keys=True).encode()
    files['SHA256SUMS.txt'] = ''.join(sha256(data).hexdigest()+'  '+name+'\n'
                                     for name, data in sorted(files.items())).encode()
    buf = io.BytesIO()
    with ZipFile(buf, 'w') as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2026, 12, 20, 11, 41, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
    return buf.getvalue()


def verify(blob):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        with ZipFile(io.BytesIO(blob)) as bundle:
            pairs = [line.split('  ', 1) for line in bundle.read('SHA256SUMS.txt').decode().splitlines()]
            keys = {n for _, n in pairs} | {'SHA256SUMS.txt'}
            expected = {asset_name(v) for v in soak.PINS}
            expected.update({'example.jsonl','history.json','simulation.json','README.md','SHA256SUMS.txt'})
            expected.update((Path('OrbitDesk') / folder / name).as_posix()
                            for folder, names in GROUPS.items() for name in names)
            if keys != expected or len(pairs)+1 != len(keys) or sorted(keys) != sorted(bundle.namelist()):
                raise ValueError('Unexpected file list')
            for digest, name in pairs:
                data = bundle.read(name)
                path = (work / name).resolve()
                if not path.is_relative_to(work) or sha256(data).hexdigest() != digest:
                    raise ValueError(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        env = dict(os.environ, PYTHONPATH='', PYTHONNOUSERSITE='1')

        def run(*cmd, data=None):
            return subprocess.run([sys.executable, '-B', '-S', '-m', *cmd], cwd=work, env=env,
                                  check=True, input=data, stdout=subprocess.PIPE, timeout=100).stdout

        run('unittest', 'OrbitDesk.qa.test_soak', 'OrbitDesk.band.test_incidents', 'OrbitDesk.band.test_pending',
            'OrbitDesk.band.test_health', 'OrbitDesk.band.test_refresh', 'OrbitDesk.qa.test_replay', '-q')
        data = run('OrbitDesk.qa.replay', '--history', data=(work/'example.jsonl').read_bytes())
        if json.loads(data) != json.loads((work/'history.json').read_bytes()):
            raise ValueError('Replay mismatch')
        rows = [json.loads(x) for x in run('OrbitDesk.qa.soak', '--include-v8').splitlines()]
        if rows != json.loads((work/'simulation.json').read_bytes()):
            raise ValueError('Simulation mismatch')


def publish(blob):
    """Do not overwrite a kit referenced by a previously recorded hardware trial."""
    TARGET.parent.mkdir(exist_ok=True)
    if TARGET.parent.resolve()!=ROOT/"outputs":
        raise ValueError("Output directory")
    digest=sha256(blob).hexdigest()
    for dest in (TARGET,TARGET.with_name(TARGET.stem+"-"+digest[:12]+".zip")):
        if dest.is_symlink() or dest.resolve()!=dest:raise ValueError("Output location")
        try:
            with dest.open("xb") as out:out.write(blob)
        except FileExistsError:
            if not dest.is_file() or dest.stat().st_size!=len(blob) or dest.read_bytes()!=blob:continue
        if dest.read_bytes()!=blob:raise ValueError("Write verification")
        return dest
    raise ValueError("Both kit names are already in use")


def main():
    if not __debug__:
        raise RuntimeError('Run tests with Python assertions enabled')
    blob = build()
    verify(blob)
    target=publish(blob)
    print(sha256(target.read_bytes()).hexdigest(),target.name)


if __name__ == '__main__':
    main()
