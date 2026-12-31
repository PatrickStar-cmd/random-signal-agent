"""Session notebooks hold frozen data and replay settings independently of the editable canvas."""
from base64 import b64decode
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
from uuid import uuid4

from PIL import Image

from src.communication_studio import validate_document
from src.workbench import VERSION

KINDS = {
    'run':'链路运行', 'probe':'探针观察', 'instrument':'仪器测量', 'diagnosis':'诊断对照',
    'trace':'误码追踪', 'study':'扫描与优化', 'analysis':'统计实验', 'board':'开发板记录',
    'depth':'整帧误码分析', 'research':'智能研究', 'capture':'自主接收',
    'note':'实验批注', 'sweep':'性能曲线', 'prediction':'预测实验', 'joint':'联合验证',
}


def _text(value, limit):
    if not isinstance(value,str) or len(value)>limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',value):
        raise ValueError(f'请将该段文字控制在 {limit} 字以内并使用可打印字符。')
    return value.strip()


def _image(data):
    if not data:
        return ''
    if not isinstance(data,str) or not data.startswith('data:image/png;base64,'):
        raise ValueError('请选择 PNG 实验图。')
    try:
        with Image.open(io.BytesIO(b64decode(data.split(',',1)[1],validate=True)),formats=['PNG']) as im:
            if im.width*im.height>12_000_000:
                raise ValueError('请将图片调整至 1200 万像素以内。')
            im.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('请重新采集完整的实验图。') from exc
    return data


def _snapshot(item):
    kind=item.get('kind')
    if kind not in KINDS:
        raise ValueError('请选择实验记录类型。')
    doc=item.get('document')
    if doc:
        doc=validate_document(doc)
        # Restoring a note always creates a detached working copy.
        for key in ('projectId','projectVersion','result','workbenchResult','graphResult'):
            doc.pop(key,None)
    details=item.get('details',{})
    metrics=item.get('metrics',{})
    if not isinstance(details,dict) or not isinstance(metrics,dict):
        raise ValueError('记录需要测量详情和指标表。')
    numbers={_text(k,100):v for k,v in metrics.items() if type(v) in (int,float) and math.isfinite(v)}
    return dict(id=uuid4().hex,kind=kind,category=KINDS[kind],title=_text(item.get('title'),200),
                created=datetime.now(timezone.utc).isoformat(),version=VERSION,
                project=doc.get('name','通信实验') if doc else '',seed=doc['program']['seed'] if doc else None,
                summary=_text(item.get('summary',''),12000),metrics=numbers,
                image=_image(item.get('image')),document=doc,details=details,
                note='',marked='',bookmark=False)


class Notebook:
    def __init__(self,root):
        self.base=Path(root)/'communication-notes'

    def directory(self,session):
        return self.base/hashlib.sha256(session.encode()).hexdigest()

    @staticmethod
    def _path(folder,key):
        if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{32}',key):
            raise ValueError('实验记录编号无效。')
        path=folder/(key+'.json')
        if not path.is_file():
            raise KeyError('请选择当前会话中的实验记录。')
        return path

    @staticmethod
    def _write(path,value):
        tmp=path.with_suffix('.'+uuid4().hex+'.part')
        tmp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')),'utf8')
        tmp.replace(path)

    def selected(self,session,ids):
        if not isinstance(ids,list) or not 1<=len(ids)<=12:
            raise ValueError('请选择 1 至 12 份实验记录。')
        folder=self.directory(session)
        return [json.loads(self._path(folder,key).read_bytes()) for key in ids]

    def handle(self,session,payload):
        op=payload.get('op','list')
        directory=self.directory(session)
        if op=='list':
            items=[]
            for path in directory.glob('*.json'):
                data=json.loads(path.read_bytes())
                items.append({k:data[k] for k in ('id','title','created','seed','kind','category','project','bookmark')})
            return {'items':sorted(items,key=lambda x:x['created'],reverse=True)}
        if op=='add':
            if not isinstance(payload.get('item'),dict):
                raise ValueError('请先选择要记入手册的观测。')
            data=_snapshot(payload['item'])
            directory.mkdir(parents=True,exist_ok=True)
            self._write(directory/(data['id']+'.json'),data)
            return {'id':data['id'],'created':data['created']}
        if op=='draft':
            from src.communication_conclusions import draft
            return draft(self.selected(session,payload.get('ids')), _text(payload.get('question',''),2000))
        path=self._path(directory,payload.get('id'))
        if op=='remove':
            path.unlink()
            return {'removed':True}
        data=json.loads(path.read_bytes())
        if op=='get':
            return data
        if op!='edit':
            raise ValueError('请选择手册操作。')
        if 'note' in payload:
            data['note']=_text(payload['note'],8000)
        if 'marked' in payload:
            data['marked']=_image(payload['marked'])
        if 'bookmark' in payload:
            data['bookmark']=payload['bookmark'] is True
        self._write(path,data)
        return {'id':data['id']}

    def export(self,session,payload):
        from src.communication_conclusions import render
        records=self.selected(session,payload.get('ids'))
        return render(records,payload)
