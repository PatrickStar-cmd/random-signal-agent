"""Download and verify the optional measurements used by the lab. Run with pa or black."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.ocean_replay import FILES, _cache


def fetch(url, path, checksum, size=None):
    def check(file):
        with file.open('rb') as stream:
            algorithm = 'sha256' if size is None else lambda: hashlib.md5(usedforsecurity=False)
            if hashlib.file_digest(stream, algorithm).hexdigest() != checksum:
                raise ValueError(f'数据校验失败，请核对 {file}')

    if path.exists():
        check(path)
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        partial = path.with_suffix(path.suffix+'.part')
        start = partial.stat().st_size if size and partial.exists() else 0
        with partial.open('ab' if start else 'wb') as output:
            if size is None:
                with urlopen(url, timeout=60) as response:
                    output.write(response.read())
            while size and start < size:
                end = min(start + (4 << 20), size)-1
                request = Request(url, headers={'Range':f'bytes={start}-{end}'})
                with urlopen(request, timeout=60) as response:
                    if response.status != 206 or response.headers['Content-Range'] != f'bytes {start}-{end}/{size}':
                        raise ValueError('数据源返回了错误的采样文件区间。')
                    chunk = response.read()
                    if len(chunk) != end-start+1:
                        raise ValueError('分段长度校验失败，请重新运行以续传。')
                    output.write(chunk)
                start = end + 1
                print(f'{path.name}  {start}/{size}', flush=True)
        check(partial)
        partial.rename(path)
    print('已校验', path.resolve())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', choices=['pa','black'])
    if parser.parse_args().dataset == 'black':
        for name, size in [('black_noise.mat', 104793), ('black.mat', 161710585)]:
            fetch(f'https://zenodo.org/api/records/21287414/files/{name}/content',
                  _cache()/name, FILES[name], size)
    else:
        folder = Path(os.environ.get('OPENDPD_DATASETS', ROOT/'data'/'opendpd'))
        manifest = json.loads((ROOT/'config/opendpd.json').read_text(encoding='utf-8'))
        for name, digest in manifest['sha256'].items():
            fetch(f"https://raw.githubusercontent.com/lab-emi/OpenDPD/{manifest['revision']}/datasets/{name}",
                  folder/name, digest)
