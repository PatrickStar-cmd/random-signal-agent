"""Describe only recorded observations, then render reviewed chapters with the same figure order."""
from base64 import b64decode
from html import escape
from io import BytesIO
import re

from src import communications as c
from src.communication_notebook import _text
from src.communication_sweep import interval
from src.communication_study import _theory

LABELS = dict(ber='BER',fer='FER',coded_ber='译码前 BER',bit_errors='误码数',bit_count='信息位数',
              evm_percent='EVM (%)',throughput='吞吐率 (bit/s)',net_bit_rate='净速率 (bit/s)',
              latency_ms='帧时长 (ms)',resources='输出数组 (B)',rmse='RMSE')
CHAPTERS = ('实验目的','实验原理','实验系统','参数设置','实验过程','实验结果','误差分析','实验结论')


def _numbers(m):
    names=[k for k in LABELS if k in m] or list(m)
    return '，'.join(f'{LABELS.get(k,k)} {m[k]:.6g}' for k in names[:10])


def _points(item):
    d=item['details']
    if item['kind']=='sweep':
        for curve in d['sweeps']:
            if curve.get('parameter','esn0_db') in ('snr_db','esn0_db'):
                yield curve['name'],curve['points']
    elif item['kind']=='study':
        groups={}
        result=d['snapshot']['result']
        for row in result['rows']:
            m=row['metrics']
            if 'esn0_db' in m:
                name=row['label'] if result['settings']['mode']=='compare' else '扫描'
                groups.setdefault(name,[]).append(dict(m,db=row['params'].get('ebn0_db',m['esn0_db'])))
        yield from groups.items()
    elif item['kind']=='analysis':
        for grid in d['result'].get('grids',[]):
            yield grid['label'],[dict(p['metrics'],db=p['db']) for p in grid['points']]


def _interpret(item,question):
    doc=item['document']
    m=item['metrics']
    blocks=doc['program']['blocks'] if doc else []
    hamming=any(b['kind']=='hamming_decode' for b in blocks)
    extra=[]
    if 'ber' in m and m.get('bit_count') and 'bit_errors' in m:
        lo,hi=interval(m['bit_errors'],m['bit_count'])
        extra.append(f"信息位误码 {m['bit_errors']}/{m['bit_count']}，BER {m['ber']:.5g}，95% Wilson 区间 [{lo:.4g}, {hi:.4g}]。")
        if hamming and m.get('coded_bit_count') and 'coded_bit_errors' in m:
            n,e=m['coded_bit_count'],m['coded_bit_errors']
            extra.append(f"Hamming 译码前码位误码 {e}/{n}，码位 BER {e/n:.5g}。译码后按信息位统计。")
    if item['kind'] in ('trace','instrument','board','study','research','capture','depth') and item['summary']:
        extra.append(item['summary'])
    if item['kind']=='diagnosis' and item['details'].get('causes'):
        extra.append(item['details']['causes']['summary'])
    if item['kind']=='analysis':
        r=item['details']['result']
        if r['mode']=='paired':
            a,b,delta=(r['summaries'][k] for k in ('a','b','delta'))
            lo,hi=delta['ci']
            trend='区间跨越或触及零，增加种子复验方向。' if lo<=0<=hi else ('A 较高。' if lo>0 else 'B 较高。')
            extra.append(f"{len(r['frames'])} 对种子中 {r['matched']} 对输入标识一致。{r['metric']} 均值 A {a['mean']:.5g}，B {b['mean']:.5g}，"
                         f"配对差 A 减 B 为 {delta['mean']:.5g}，95% 区间 [{lo:.5g}, {hi:.5g}]。{trend}")
        else:
            for g in r['grids']:
                if 'gain_db' in g:
                    extra.append(f"{g['label']} 相对 {r['grids'][0]['label']} 在目标 BER {r['limits']['ber']:.5g} 的增益为 {g['gain_db']:.4g} dB。")
            extra.append(item['summary'])
    theory=[]
    if doc and not doc.get('graph') and 'ber' in m and item['kind'] in ('run','diagnosis','study','probe','trace'):
        ref=m.get('theory_ber') if item['kind']=='study' else _theory(doc)
        if ref is not None:
            theory.append((m['ber'],ref,'当前设置'))
    noise=next((b['params'] for b in blocks if b['kind'] in ('awgn','sample_awgn','complex_awgn')), {})
    if 'evm_percent' in m and re.search('evm|信噪比|snr',question,re.I):
        db=noise.get('esn0_db',noise.get('snr_db'))
        setting=f'发送端设置 {db:g} dB，' if db is not None else ''
        extra.append(f"{setting}EVM {m['evm_percent']:.5g}%。对齐参考与接收星座，依次复验增益、相位和噪声，按 EVM 降幅判断主因。")
    for label,points in _points(item):
        pts=sorted((p for p in points if p.get('ber') is not None),key=lambda p:p['db'])
        for p in pts:
            if p.get('theory_ber') is not None:
                theory.append((p['ber'],p['theory_ber'],f"{label} {p['db']:g} dB"))
        if len(pts)<2:
            continue
        end=pts[-3:]
        first,last=end[0],end[-1]
        rates=[p['ber'] for p in end]
        if len(end)==3 and min(rates)>0 and max(rates)<=min(rates)*1.2:
            trend='末三点 BER 极差在最小值的 20% 以内，呈平台迹象。增加帧数并分别复验同步、频偏与码间干扰。'
        elif max(rates)==0:
            trend='本段观测为零误码，可增加传输位数以收紧区间上限。'
        else:
            trend='建议在末段追加种子并核对置信区间。'
        extra.append(f"{label} 从 {first['db']:g} 到 {last['db']:g} dB，末段 BER 依次为 "+'、'.join(f'{v:.5g}' for v in rates)+'。'+trend)
        a,b=pts[0].get('evm_percent'),last.get('evm_percent')
        if a is not None and b is not None:
            extra.append(f"{pts[0]['db']:g} 至 {last['db']:g} dB，EVM 从 {a:.4g}% 变到 {b:.4g}%。")
    if theory:
        measured,ref,label=max(theory,key=lambda row:abs(row[0]-row[1]))
        extra.append(f"{label} 的观测 BER {measured:.5g}，理论 BER {ref:.5g}，观测减理论为 {measured-ref:+.5g}。")
    return ' '.join(extra) or item['summary'] or _numbers(m) or item['note']


def _caption(i,item):
    seed=item['seed']
    return f"图 {i}  {item['title']}  {item['category']}  {item['created'][:19].replace('T',' ')} UTC  v{item['version']}"+(
        f"  种子 {seed}" if seed is not None else '')


def draft(records,question):
    systems=[]; settings=[]; procedure=[]; observations=[]; analysis=[]
    for i,item in enumerate(records,1):
        doc=item['document']
        if doc:
            p=doc['program']
            chain=' → '.join(c.BLOCKS[b['kind']]['label'] for b in p['blocks'])
            systems.append(f"图 {i}  {doc['name']}  {chain}")
            settings.append(f"图 {i}  种子 {p['seed']}  码元率 {p['symbol_rate']} Bd  "+'  '.join(
                f"{k}={str(v)[:80]}" for b in p['blocks'] for k,v in b['params'].items() if k!='data'))
        procedure.append(_caption(i,item))
        observations.append(f"图 {i}  "+'  '.join(filter(None,(item['summary'],_numbers(item['metrics']),item['note']))))
        analysis.append(f"图 {i}  "+_interpret(item,question))
    conclusions=[]
    if len(records)>1:
        a=records[0]['metrics']
        for i,item in enumerate(records[1:],2):
            b=item['metrics']
            keys=[k for k in LABELS if k in a and k in b] or [k for k in a if k in b]
            if keys:
                delta='，'.join(f"{LABELS.get(k,k)} {b[k]-a[k]:+.5g}" for k in keys[:7])
                conclusions.append(f"图 {i} 减图 1  {delta}。")
    if len(records)>1:
        for key,direction,desc in [('throughput',max,'吞吐率最高'),('ber',min,'BER 最低'),('evm_percent',min,'EVM 最低')]:
            values=[r['metrics'].get(key) for r in records]
            if all(x is not None for x in values) and min(values)!=max(values):
                best=direction(values)
                refs='、'.join('图 '+str(i) for i,v in enumerate(values,1) if v==best)
                conclusions.append(f"本组观测中，{refs} 的{desc}，{LABELS[key]} 为 {best:.5g}。")
        seeds={r['seed'] for r in records if r['seed'] is not None}
        if len(seeds)>1:
            conclusions.append('各记录使用了不同种子，建议用配对统计复验差异。')
    if not conclusions:
        conclusions.extend(analysis)
    if re.search('增益|hamming',question,re.I) and not any('的增益为' in s for s in analysis):
        conclusions.append('在自适应实验中选择编码对照，固定目标 BER，比较各方案所需的 Eb/N0。')
    if re.search('理论',question) and not any('理论 BER' in s for s in analysis):
        conclusions.append('选择随机比特、调制、AWGN、匹配解调及接收端组成的基准链路，扫描各点的理论与观测 BER。')
    if re.search('平台|地板|平层|平坦',question) and not any('末段 BER' in s for s in analysis):
        conclusions.append('连续扫描至少三个高信噪比点，观察 BER 趋势并增加每点的统计位数。')
    principle='记录信源、随机种子和各级观测，依据相同口径的指标比较方案。'
    if any('ber' in r['metrics'] for r in records):
        principle+=' BER 为错误信息位数与总信息位数之比。用 Wilson 区间描述有限样本下的估计范围。'
    values=[question or '记录通信链路各级信号，比较方案的误码和传输性能。',principle,
            '\n'.join(systems) or '外部信号与虚拟仪器','\n'.join(settings) or '采用记录中的采集窗口和仪器设置。',
            '\n'.join(procedure),'\n'.join(observations),'\n'.join(analysis),'\n'.join(conclusions)]
    return dict(answer='\n'.join(dict.fromkeys(analysis+conclusions)),
                sections=[dict(title=t,text=s[:12000]) for t,s in zip(CHAPTERS,values)])


def render(records,payload):
    fmt=payload.get('format')
    title=_text(payload.get('title',''),100) or '通信原理实验报告'
    author=_text(payload.get('author',''),80)
    sections=payload.get('sections')
    if not isinstance(sections,list) or not 1<=len(sections)<=8:
        raise ValueError('请勾选要导出的章节。')
    parts=[]
    for s in sections:
        if not isinstance(s,dict) or s.get('title') not in CHAPTERS:
            raise ValueError('请选择实验报告章节。')
        parts.append((s['title'],_text(s.get('text'),12000)))
    figures=[(_caption(i,r),r['marked'] or r['image'],r['note']) for i,r in enumerate(records,1)]
    def raw(url):
        return BytesIO(b64decode(url.split(',',1)[1]))
    if fmt=='html':
        def lines(x):
            return escape(x).replace('\n','<br>')
        out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>'+escape(title)+'</title><style>body{color:#173b4b;background:#fffef6;font:16px/1.8 serif;max-width:900px;margin:auto;padding:4%}h2{border-bottom:1px solid #72a2ad}figure{margin:2em 0;break-inside:avoid}img{max-width:100%}p{overflow-wrap:anywhere}</style>',
             '<h1>'+lines(title)+'</h1><p>'+lines(author)+'</p>']
        for head,body in parts:
            out.append('<h2>'+lines(head)+'</h2><p>'+lines(body)+'</p>')
        for caption,url,note in figures:
            img='<img alt="观测图" src="'+url+'">' if url else ''
            out.append('<figure>'+img+'<figcaption>'+lines(caption)+'</figcaption><p>'+lines(note)+'</p></figure>')
        return ('\n'.join(out)+'</html>').encode(),'text/html'
    if fmt=='md':
        def md(s):
            return re.sub(r'([\\*_\[\]#>!|~' + chr(96) + r'])',r'\\\1',escape(s,quote=False))
        out=['# '+md(title),md(author)]
        for head,body in parts:
            out.extend(('## '+head,md(body)))
        for caption,url,note in figures:
            if url:
                out.append('![观测图]('+url+')')
            out.extend((md(caption),md(note)))
        return '\n\n'.join(out).encode(),'text/markdown'
    output=BytesIO()
    if fmt=='docx':
        from docx import Document
        from docx.shared import Cm,Pt
        from docx.oxml.ns import qn
        doc=Document()
        doc.core_properties.title=title
        doc.core_properties.author=author
        for style in ('Normal','Heading 1','Title','Caption'):
            st=doc.styles[style]
            st.font.name='Calibri'
            st.element.rPr.rFonts.set(qn('w:eastAsia'),'宋体' if style=='Normal' else '微软雅黑')
        doc.styles['Normal'].font.size=Pt(11)
        doc.add_heading(title,0)
        if author:
            doc.add_paragraph(author)
        for head,body in parts:
            doc.add_heading(head,1)
            doc.add_paragraph(body)
        for caption,url,note in figures:
            if url:
                picture=doc.add_picture(raw(url),width=Cm(15))
                if picture.height>Cm(18):
                    picture.width=int(picture.width*Cm(18)/picture.height)
                    picture.height=Cm(18)
                doc.paragraphs[-1].paragraph_format.keep_with_next=True
            doc.add_paragraph(caption,'Caption')
            if note:
                doc.add_paragraph(note)
        doc.save(output)
        return output.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    if fmt!='pdf':
        raise ValueError('请选择 PDF、Word、Markdown 或 HTML。')
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Image
    from src import pdf_report
    from src.communication_report import printable
    pdf_report._font()
    doc=SimpleDocTemplate(output,pagesize=A4,title=title,author=author,leftMargin=48,rightMargin=48,topMargin=48,bottomMargin=50)
    flow=[]
    def para(s,size=11,keep=False):
        style=ParagraphStyle('report',fontName=pdf_report.FONT,fontSize=size,leading=size*1.55,spaceAfter=10,
                             keepWithNext=keep,wordWrap='CJK',textColor='#15445b')
        flow.append(Paragraph(escape(printable(s)).replace('\n','<br/>'),style))
    para(title,21)
    if author:
        para(author)
    for head,body in parts:
        para(head,16,True)
        para(body)
    for caption,url,note in figures:
        if url:
            img=Image(raw(url),width=doc.width-16,height=370,kind='proportional')
            img.keepWithNext=True
            flow.append(img)
        para(caption,9)
        if note:
            para(note)
    def footer(canvas,doc):
        canvas.setFont(pdf_report.FONT,9)
        canvas.drawString(48,26,'谛听  通信原理实验室')
        canvas.drawRightString(A4[0]-48,26,str(doc.page))
    doc.build(flow,onFirstPage=footer,onLaterPages=footer)
    return output.getvalue(),'application/pdf'
