"""Geometry-first layout helpers. No case-specific content or answers."""
import re
import math
import unicodedata
from collections import Counter, defaultdict

CJK = re.compile(r'[\u3400-\u9fff]')
LABEL = re.compile(r'^(?:(?P<en>table|fig(?:ure)?\.?|algorithm|scheme)\s*|(?P<cn>表|图|算法)\s*)(?P<num>S?\d+(?:[.．-]\d+)*|[IVX]+)(?!\d)', re.I)
BODY_REF = re.compile(r'^\s*(?:shows?|illustrates?|presents?|compares?|summarizes?|reports?|is\b|are\b|中|所示|显示|展示|给出|可以|为|的)', re.I)
END_SECTIONS = re.compile(r'^(?:appendix|supplement|acknowledg|致谢|附录|攻读|学位论文原创)', re.I)

def clean(text):
    return ' '.join(unicodedata.normalize('NFKC', text).split())

def union(boxes):
    return [round(v, 2) for v in (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))]

def center(b):
    b = b['bbox'] if isinstance(b, dict) else b
    return ((b[0]+b[2])/2, (b[1]+b[3])/2)

def inside(b, box, pad=0):
    x,y=center(b)
    return box[0]-pad<=x<=box[2]+pad and box[1]-pad<=y<=box[3]+pad

def overlap_x(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))

def rows(items, tolerance=2.6):
    """Baseline groups, excluding superscript height from the baseline vote."""
    groups=[]
    for item in sorted(items,key=lambda x:(x['bbox'][1],x['bbox'][0])):
        box=item['bbox']; cy=center(box)[1]
        match=None
        for g in groups[-6:]:
            gb=g['bbox']; ov=min(gb[3],box[3])-max(gb[1],box[1])
            if abs(cy-center(gb)[1])<=tolerance or (max(box[3]-box[1],gb[3]-gb[1])<2*min(box[3]-box[1],gb[3]-gb[1]) and ov>=.65*min(box[3]-box[1],gb[3]-gb[1])):
                match=g;break
        if match is None:
            groups.append({'bbox':list(box),'items':[item]})
        else:
            match['items'].append(item);match['bbox']=union([match['bbox'],box])
    for g in groups:g['items'].sort(key=lambda x:x['bbox'][0])
    return sorted(groups,key=lambda g:g['bbox'][1])

def join(items):
    text=' '.join(i.get('text',i.get('raw_text','')).strip() for i in items)
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',text)

def label_info(block):
    text=clean(block['raw_text']);m=LABEL.match(text)
    if re.search(r'\.{3}|…|\.{1}\s*\d+\s*$', text) and re.search(r'\.{3}|…',text):return None
    if not m:return None
    tail=text[m.end():]
    if BODY_REF.match(tail.lstrip(' .,，:：')) or re.match(r'^\s*,',tail) or re.match(r'^\s*[.]?\s*(?:where|since|we|our|as|when|which|that)\b',tail,re.I):return None
    # An English prose reference commonly has a period then a sentence verb.
    typ=(m.group('en') or m.group('cn')).lower().rstrip('.')
    typ='table' if typ in ('table','表') else 'algorithm' if typ in ('algorithm','算法') else 'figure'
    return {'type':typ,'number':m.group('num'),'end':m.end()}

def headers_footers(pages, metas):
    candidates=Counter()
    for blocks,meta in zip(pages,metas):
        w,h=meta[:2]
        for b in blocks:
            t=clean(b['raw_text'])
            if t and b['bbox'][1]<.13*h:
                key=re.sub(r'\d+','#',re.sub(r'\s+','',t))
                candidates[key]+=1
    for blocks,meta in zip(pages,metas):
        w,h=meta[:2]
        for b in blocks:
            t=clean(b['raw_text']);bb=b['bbox']
            if not t:continue
            key=re.sub(r'\d+','#',re.sub(r'\s+','',t))
            page_number=bool(re.fullmatch(r'(?:\d{1,5}|[IVXLCDM]{1,9})',t))
            if page_number and bb[1]>.85*h and .2*w<center(b)[0]<.8*w:
                b['kind']='footer'
            elif bb[1]<.13*h and candidates[key]>=max(2,min(4,len(pages)//6)):
                b['kind']='header'
            elif (re.search(r'arXiv:',t,re.I) and (bb[0]<45 or bb[1]<.08*h)) or (bb[1]<.065*h and re.search('Open Access|Computer Vision Foundation|accepted version',t,re.I)) or (bb[1]>.92*h and re.search(r'知网|cnki[.]net',t,re.I)):
                b['kind']='watermark'

def column_split(blocks,w,h):
    # Demand actual prose in both columns. Graph labels and tables cannot vote.
    prose=[]
    for b in blocks:
        t=b['raw_text'].strip()
        if b['kind'] in ('header','footer','watermark','table','figure','figure_text','caption','algorithm'):continue
        if .13*h<=b['bbox'][1]<=.90*h and (len(CJK.findall(t))>=12 or len(re.findall(r'[A-Za-z]{2,}',t))>=5):prose.append(b)
    wide=[b for b in prose if b['bbox'][0]<.4*w and b['bbox'][2]>.65*w]
    narrow=[b for b in prose if b not in wide]
    if len(wide)>=4 and len(wide)>=len(narrow)*.45:return None
    left=[b for b in narrow if b['bbox'][0]<.45*w and b['bbox'][2]<.57*w]
    right=[b for b in narrow if b['bbox'][0]>.45*w]
    if len(left)<5 or len(right)<5:return None
    ov=min(max(b['bbox'][3] for b in left),max(b['bbox'][3] for b in right))-max(min(b['bbox'][1] for b in left),min(b['bbox'][1] for b in right))
    if ov<.12*h:return None
    le=sorted(b['bbox'][2] for b in left)[int(.85*(len(left)-1))]
    ri=sorted(b['bbox'][0] for b in right)[int(.15*(len(right)-1))]
    return (le+ri)/2 if ri-le>=4 else None

def order_page(blocks,w,h):
    split=column_split(blocks,w,h)
    for b in blocks:
        b['column']=0 if split is None or center(b)[0]<split else 1
        b['wide']=split is not None and b['bbox'][0]<split-5 and b['bbox'][2]>split+5
        b['zone']=0
    if split is None:
        ordered=[b for g in rows(blocks) for b in g['items']]
    else:
        # Full-width content separates vertical bands; avoid ordering a wide
        # table after all body text. The running header/footer is kept outside.
        wide=[b for b in blocks if b['wide'] and b['kind'] not in ('header','footer','watermark')]
        bands=rows(wide,3)
        cuts=[]
        for g in bands:
            if not cuts or g['bbox'][1]>cuts[-1][1]+3:cuts.append([g['bbox'][1],g['bbox'][3]])
            else:cuts[-1][1]=max(cuts[-1][1],g['bbox'][3])
        def key(b):
            if b['kind']=='header':return (-2,0,b['bbox'][1],b['bbox'][0])
            if b['kind']=='footer':return (100000,0,b['bbox'][1],b['bbox'][0])
            cy=center(b)[1];zone=sum(2 for lo,hi in cuts if cy>hi)
            spanning=next((k for k,(lo,hi) in enumerate(cuts) if lo-1<=cy<=hi+1),None)
            if spanning is not None:zone=2*spanning+1
            b['zone']=zone
            return (zone,0 if b['wide'] else b['column'],b['bbox'][1],b['bbox'][0])
        ordered=sorted(blocks,key=key)
    for i,b in enumerate(ordered):b['order']=i
    return ordered,2 if split else 1

def headings(pages,body_font):
    known=re.compile(r'^(?:abstract|summary|introduction|related work|references|bibliography|conclusion(?:s)?|acknowledg(?:e)?ments?|摘\s*要|参考文献|致\s*谢|目\s*录|图表目录)$',re.I)
    number=re.compile(r'^(\d{1,2}(?:[.]\d{1,2}){0,4})[.]?\s+(.{1,100})$')
    for blocks in pages:
        for b in blocks:
            if b['kind'] not in ('body','heading'):continue
            b['kind']='body';b.pop('_heading',None)
        # Page-local column margins: the right column has its own left edge.
        col_left = {}
        for col in {b.get('column', 0) for b in blocks}:
            edges = sorted(b['bbox'][0] for b in blocks
                           if b.get('column', 0) == col and b['kind'] == 'body'
                           and b['raw_text'].strip() and not b.get('wide'))
            if edges:
                index = 0.1 * (len(edges) - 1)
                lower = int(index)
                upper = min(lower + 1, len(edges) - 1)
                col_left[col] = edges[lower] + (index - lower) * (edges[upper] - edges[lower])
        for g in [g for col in sorted({b.get('column',0) for b in blocks}) for g in rows([b for b in blocks if b['kind']=='body' and b.get('column',0)==col])]:
            bs=g['items'];text=clean(join(bs))
            if re.search(r'\.{4}|…{2}|．{4}',text):continue
            if len(text)>110 or re.search(r'https?://|\[\d+\]',text):continue
            first=bs[0];font=max(x['font_size'] for x in bs)
            if first['bbox'][1]<70:continue
            m=number.match(text)
            if not m:
                m=re.match(r'^(第[一二三四五六七八九十百\d]+[章节])\s*(.{1,70})$',text)
            roman=re.match(r'^([IVX]+)[.]\s+(.{1,90})$',text)
            letter=re.match(r'^([A-Z])[.]\s+(.{1,80})$',text)
            title=m.group(2) if m else roman.group(2) if roman else letter.group(2) if letter else text
            # Stop ordinary numbered sentences; CJK section titles rarely have
            # punctuation, and English headings do not end in prose punctuation.
            plausible=not re.search(r'[，。；;!?]|[,;:-]$',title) and not re.match(r'^\d',title)
            if m and not CJK.search(title):
                plausible=plausible and len(title.split())<=12 and sum(w[0].islower() for w in title.split() if w.isalpha() and len(w)>2)<=2
            numbered=bool(m or roman or letter) and plausible
            if not numbered and not known.fullmatch(text):continue
            if m and m.group(1).isdigit() and not CJK.search(title) and not re.match(r'^\d+[.]\s',text):
                if len(re.sub(r'[^A-Za-z]','',title))<3 or re.search(r'\d',title):continue
            abstract_top=min((x['bbox'][1] for x in blocks if re.fullmatch(r'abstract|摘\s*要',clean(x['raw_text']),re.I)),default=0)
            if numbered and first['page']==1 and first['bbox'][1]<abstract_top:continue
            if numbered and first['bbox'][0]>300 and len(CJK.findall(text))>5:continue
            if m and m.group(1).startswith('第') and re.search(r'[,，。；;!?]',title):continue
            if numbered and (re.match(r'^[+−=∶:<>/]',title) or re.search(r'Conv\d|[=∑∈]',title) or len(title)>70):continue
            left = col_left.get(first.get('column', 0), first['bbox'][0])
            if numbered and not (first['bbox'][0] - left < 90 or (roman and first['bbox'][0] < 350)):continue
            num=m.group(1) if m else roman.group(1) if roman else letter.group(1) if letter else ''
            level=num.count('.')+1 if m and re.match(r'^\d',num) else 2 if letter else 1
            ids=[b['block_id'] for b in bs]
            first['_heading']={'number':num,'title':title,'level':level,'evidence_ids':ids,'bbox':union([b['bbox'] for b in bs])}
            for b in bs:b['kind']='heading'

def sections(blocks):
    roots=[];stack=[]
    for b in blocks:
        h=b.get('_heading')
        if not h:continue
        s={**h,'page':b['page'],'order':b['order'],'block_id':b['block_id'],'children':[]}
        while stack and stack[-1]['level']>=s['level']:stack.pop()
        if stack:stack[-1]['children'].append(s)
        else:roots.append(s)
        stack.append(s)
    return roots

def captions(blocks):
    caps=[]
    index_page=any(re.fullmatch(r'表清单|图清单|图目录|表目录|List of (?:Tables|Figures)',clean(b['raw_text']),re.I) for b in blocks) or sum(bool(label_info(b)) for b in blocks if b['raw_text'].strip())>=6 and sum(bool(re.fullmatch(r'\d{1,3}',b['raw_text'].strip())) for b in blocks)>=6
    for b in blocks:
        if index_page:continue
        if b['kind'] not in ('body','caption','heading'):continue
        if b['bbox'][3]-b['bbox'][1]>30:continue
        info=label_info(b)
        if not info or info['type']=='algorithm':continue
        right=[x for x in blocks if x is not b and x['bbox'][0]>=b['bbox'][2] and x['bbox'][0]-b['bbox'][2]<28 and abs(center(x)[1]-center(b)[1])<3 and x['bbox'][3]-x['bbox'][1]<25]
        if right and label_info({'raw_text':b['raw_text']+' '+join(sorted(right,key=lambda x:x['bbox'][0]))}) is None:continue
        b['kind']='caption'
        caps.append({'caption_id':'caption-'+b['block_id'],'page':b['page'],'type':info['type'],'number':info['number'],'text':b['raw_text'].strip(),'bbox':list(b['bbox']),'evidence_ids':[b['block_id']],'_anchor':b})
    anchors={c['_anchor']['block_id'] for c in caps}
    for c in caps:
        b=c['_anchor'];last=b;size=b['font_size'];bb=b['bbox']
        for g in rows([x for x in blocks if x['page']==b['page'] and x['block_id'] not in anchors and x['kind'] in ('body','caption')]):
            if any(x['block_id'] in c['evidence_ids'] for x in g['items']):continue
            same_line=min(g['bbox'][3],bb[3])-max(g['bbox'][1],bb[1])>.5*min(g['bbox'][3]-g['bbox'][1],bb[3]-bb[1])
            # Never join the neighboring column on the same baseline.
            relevant=[x for x in g['items'] if x['bbox'][3]-x['bbox'][1]<30 and (overlap_x(x['bbox'],bb)>0 or (same_line and 0<=x['bbox'][0]-bb[2]<20))]
            if not relevant:continue
            gb=union([x['bbox'] for x in relevant]);gap=gb[1]-last['bbox'][3]
            if not same_line:
                if gap<-.5:continue
                line_h=max(5,last['bbox'][3]-last['bbox'][1])
                if gap>max(5,line_h*.55):break
                if size and any(x['font_size']>size+.45 for x in relevant):break
                if any(x.get('_heading') for x in relevant):break
                if len(CJK.findall(c['text']))>2:break  # CJK captions are generally a single visual line.
            for x in relevant:
                if x['block_id'] in c['evidence_ids']:continue
                x['kind']='caption';c['text']+=' '+x['raw_text'].strip();c['evidence_ids'].append(x['block_id'])
            c['bbox']=union([c['bbox'],gb]);last={'bbox':gb}
        c.pop('_anchor')
    return caps

def page_words(blocks):
    result=[];seen=set()
    for b in blocks:
        for w in b.get('words',[]):
            key=tuple(w)
            if key not in seen:seen.add(key);result.append({'bbox':list(w[:4]),'text':w[4]})
    return result

def clusters(values,tolerance=2):
    gs=[]
    for v in sorted(values):
        if gs and v-sum(gs[-1])/len(gs[-1])<=tolerance:gs[-1].append(v)
        else:gs.append([v])
    return [sum(g)/len(g) for g in gs]

def markdown(grid):
    if not grid:return ''
    def cell(x):return str(x).replace('|','\\|').replace('\n',' ')
    return '\n'.join(['| '+' | '.join(cell(v) for v in grid[0])+' |','| '+' | '.join(['---']*len(grid[0]))+' |']+['| '+' | '.join(cell(v) for v in r)+' |' for r in grid[1:]])

def grid_table(ws,box,edges,table_id,page,native=None):
    ws=[w for w in ws if inside(w,box,1)]
    bands=rows(ws,2.5)
    for g in list(bands):
        if re.fullmatch(r'[√✓✔\s]+',join(g['items'])):
            candidates=[x for x in bands if x is not g and any(re.search(r'\d',w['text']) for w in x['items']) and abs(center(x['bbox'])[1]-center(g['bbox'])[1])<10]
            if candidates:
                following=[x for x in candidates if x['bbox'][1]>=g['bbox'][1]-1]
                target=min(following or candidates,key=lambda x:abs(center(x['bbox'])[1]-center(g['bbox'])[1]));target['items']+=g['items'];target['items'].sort(key=lambda x:x['bbox'][0]);target['bbox']=union([target['bbox'],g['bbox']]);bands.remove(g)
    if len(bands)<2 or len(edges)<3:return None
    nr,nc=len(bands),len(edges)-1
    grid=[['']*nc for _ in bands];cells=[]
    for ri,band in enumerate(bands):
        buckets=defaultdict(list)
        for w in band['items']:
            cx=center(w)[0]
            ci=min(nc-1,max(0,next((k for k in range(nc) if edges[k]<=cx<=edges[k+1]),nc-1)))
            buckets[ci].append(w)
        for ci in range(nc):
            group=buckets[ci];text=join(group);grid[ri][ci]=text
            cells.append({'row':ri,'col':ci,'rowspan':1,'colspan':1,'text':text,'bbox':union([x['bbox'] for x in group]) if group else None})
    def numeric_count(row):
        return sum(bool(re.match(r'^[+−-]?(?:\d|N/A)',v)) for v in row)
    header_rows=next((i for i,row in enumerate(grid) if i>0 and numeric_count(row)>=max(2,nc//2)),1)
    header_rows=min(header_rows,4)
    if native:
        for cell in cells[:header_rows*nc]:
            if not cell['text'] or cell['bbox'] is None:continue
            cx,cy=center(cell['bbox'])
            containing=[b for b in native if b[0]-1<=cx<=b[2]+1 and b[1]-1<=cy<=b[3]+1]
            if containing:
                nb=min(containing,key=lambda b:(b[2]-b[0])*(b[3]-b[1]))
                lo=max(0,min(range(nc),key=lambda k:abs(edges[k]-nb[0])))
                hi=min(nc,min(range(1,nc+1),key=lambda k:abs(edges[k]-nb[2])))
                if hi-lo>1:cell.update(col=lo,colspan=hi-lo)
    if not native and header_rows>=2:
        leaf=grid[header_rows-1]
        for ri in range(header_rows-1):
            parents=[c for c in cells if c['row']==ri and c['text'] and c['bbox']]
            for cell in parents:
                ci=cell['col'];value=leaf[ci]
                if not value:continue
                # Find the repeated leaf sequence around a centered parent.
                repeated=[i for i,v in enumerate(leaf) if v==value]
                if len(repeated)<2:continue
                step=min((b-a for a,b in zip(repeated,repeated[1:])),default=0)
                if step<2:continue
                lo=max(0,ci-step//2);hi=min(nc,lo+step)
                if hi-lo==step and all(leaf[i] for i in range(lo,hi)):
                    cell.update(col=lo,colspan=step)
    columns=[]
    for ci in range(nc):
        names=[]
        for ri in range(header_rows):
            matches=[c['text'] for c in cells if c['row']==ri and c['text'] and c['col']<=ci<c['col']+c['colspan']]
            for name in matches:
                if name not in names:names.append(name)
        columns.append(names)
    md_grid=[[' / '.join(c) for c in columns]]+grid[header_rows:]
    return {'table_id':table_id,'page':page,'bbox':box,'cells':cells,'rows':grid,'row_count':nr,'column_count':nc,'header_rows':header_rows,'columns':columns,'markdown':markdown(md_grid),'caption':None,'caption_bbox':None,'caption_evidence_ids':[],'confidence':'medium','structure_status':'recovered_text_grid','warnings':[]}

def pair_numeric_words(ws):
    out=[]
    for g in rows(ws):
        items=g['items'];i=0
        while i<len(items):
            if i+2<len(items) and re.fullmatch(r'[+−-]?\d+(?:[.]\d+)?',items[i]['text']) and items[i+1]['text']=='/' and re.fullmatch(r'\d+(?:[.]\d+)?|[-−]',items[i+2]['text']):
                out.append({'text':join(items[i:i+3]),'bbox':union([x['bbox'] for x in items[i:i+3]])});i+=3
            else:out.append(items[i]);i+=1
    return out

def numeric_edges(ws):
    # Numeric data centers have repeated x positions across data rows.
    numeric=[w for w in ws if re.fullmatch(r'[+−-]?\d+(?:[.]\d+)?%?(?:\s*/\s*(?:\d+(?:[.]\d+)?|[-−]))?|N/A|[-−]',w['text'])]
    centers=clusters([center(w)[0] for w in numeric],10)
    supported=[]
    for cx in centers:
        band=[w for w in numeric if abs(center(w)[0]-cx)<10]
        if len(rows(band))>=2:supported.append(cx)
    return supported

def tables(page,blocks,caps,warnings):
    ws=page_words(blocks);native_tables=[];out=[]
    caption_ids={bid for c in caps for bid in c['evidence_ids']}
    page_width=max((b['bbox'][2] for b in blocks),default=612)+40
    noncaption_boxes=[b['bbox'] for b in blocks if b['block_id'] in caption_ids]
    data_words=[x for x in ws if not any(inside(x,bb) for bb in noncaption_boxes)]
    if page is not None:
        try:native_tables=page.find_tables().tables
        except Exception as exc:warnings.append('table geometry unavailable: '+str(exc))
    for ni,t in enumerate(native_tables):
        box=[round(v,2) for v in t.bbox]
        words=[x for x in ws if inside(x,box,1)]
        # Avoid algorithm boxes and isolated figure labels masquerading as tables.
        nearby=[c for c in caps if c['type']=='table' and overlap_x(c['bbox'],box)>.5*min(c['bbox'][2]-c['bbox'][0],box[2]-box[0]) and min(abs(c['bbox'][3]-box[1]),abs(c['bbox'][1]-box[3]))<100]
        if not nearby or sum(bool(re.search(r'\d',x['text'])) for x in words)<4:continue
        edges=clusters([v for cell in t.cells if cell for v in [cell[0],cell[2]]],1.6)
        if nearby:
            cb=min(nearby,key=lambda c:min(abs(c['bbox'][3]-box[1]),abs(c['bbox'][1]-box[3])))['bbox']
            outside=[x for x in ws if box[2]<center(x)[0]<cb[2]+8 and box[1]<=center(x)[1]<=box[3]]
            extra_centers=numeric_edges(pair_numeric_words(outside))
            if extra_centers:
                previous=numeric_edges(pair_numeric_words(words))
                if previous:
                    edges[-1]=(max(previous)+min(extra_centers))/2
                    edges.extend((a+b)/2 for a,b in zip(extra_centers,extra_centers[1:]));edges.append(max(x['bbox'][2] for x in outside)+1)
                    box[2]=edges[-1];words=[x for x in ws if inside(x,box,1)]
        table=grid_table(words,box,edges,'table-p%d-%d'%(blocks[0]['page'],ni+1),blocks[0]['page'],[c for c in t.cells if c])
        if table:out.append(table)
    # Caption-anchored recovery for unruled tables and the Poppler engine.
    for cap in [c for c in caps if c['type']=='table']:
        cb=cap['bbox'];cw=cb[2]-cb[0]
        fullwidth=cw>page_width*.6 or (CJK.search(cap['text']) and abs(center(cb)[0]-page_width/2)<page_width*.18)
        region=(0,page_width) if fullwidth else (0,page_width/2) if center(cb)[0]<page_width/2 else (page_width/2,page_width)
        if any(min(cw,t['bbox'][2]-t['bbox'][0])/max(cw,t['bbox'][2]-t['bbox'][0])>.65 and overlap_x(cb,t['bbox'])>.7*min(cw,t['bbox'][2]-t['bbox'][0]) and min(abs(cb[3]-t['bbox'][1]),abs(cb[1]-t['bbox'][3]))<35 for t in out):continue
        candidates=[]
        for direction in [-1,1]:
            possible=[x for x in data_words if region[0]<=center(x)[0]<=region[1] and ((direction==-1 and 0<cb[1]-center(x)[1]<300) or (direction==1 and 0<center(x)[1]-cb[3]<300)) and not any(inside(x,t['bbox']) for t in out)]
            gs=rows(possible)
            if direction<0:gs=list(reversed(gs))
            selected=[];last=cb[1] if direction<0 else cb[3]
            for g in gs:
                gap=last-g['bbox'][3] if direction<0 else g['bbox'][1]-last
                if gap>(48 if not selected else 24):break
                # Captions from adjacent tables terminate a candidate.
                if any(overlap_x(c['bbox'],g['bbox'])>20 and (direction>0 and last<c['bbox'][1]<g['bbox'][3] or direction<0 and g['bbox'][1]<c['bbox'][3]<last) for c in caps if c is not cap):break
                line=g['items'];n=sum(bool(re.search(r'\d',x['text'])) for x in line)
                if len(line)<2 or (n<2 and len(join(line))>85) or (n<2 and len(re.findall(r'[A-Za-z]{2,}',join(line)))>7 and max((len(w) for w in re.findall(r'[A-Za-z]{2,}',join(line))),default=0)>9):break
                if selected and n<2 and (len(CJK.findall(join(line)))>12 or re.search(r'[!?]|[,;]',join(line)) or (len(re.findall(r'[A-Za-z]{2,}',join(line)))>=6 and re.search(r'\b(?:the|and|we|our|on|in|from|is|are)\b',join(line),re.I))):break
                if len(join(line))>155:break
                selected.extend(line);last=g['bbox'][1] if direction<0 else g['bbox'][3]
            if len(rows(selected))<3:continue
            selected=pair_numeric_words(selected)
            centers=numeric_edges(selected)
            if len(centers)<2:continue
            box=union([x['bbox'] for x in selected])
            # First column is a method/label; infer its boundary from data start.
            edges=[box[0]-.5]
            firstnum=min(centers)
            # Repeated text chunks before the numeric area reveal Method,
            # Modality/Matching columns without knowing their names.
            firstleft=min((x['bbox'][0] for x in selected if abs(center(x)[0]-firstnum)<10),default=firstnum-6)
            text_chunks=[]
            for band in rows(selected):
                line=[x for x in band['items'] if x['bbox'][2]<firstleft-1]
                chunks=[]
                for x in line:
                    if chunks and x['bbox'][0]-chunks[-1][-1]['bbox'][2]<7:chunks[-1].append(x)
                    else:chunks.append([x])
                text_chunks.extend({'bbox':union([x['bbox'] for x in ch]),'text':join(ch)} for ch in chunks)
            prefix_groups=clusters([center(x)[0] for x in text_chunks if x['bbox'][0]>box[0]+35 and not re.search(r'\d',x['text'])],10)
            supported=[v for v in prefix_groups if sum(abs(center(x)[0]-v)<12 for x in text_chunks)>=2]
            if supported:
                prefix=min(supported);pl=min(x['bbox'][0] for x in text_chunks if abs(center(x)[0]-prefix)<12)
                modelright=max((x['bbox'][2] for x in text_chunks if x['bbox'][2]<pl-3),default=box[0]+25)
                edges.append((modelright+pl)/2)
                pr=max(x['bbox'][2] for x in text_chunks if abs(center(x)[0]-prefix)<12)
                edges.append((pr+firstleft)/2)
            else:
                labelright=max((x['bbox'][2] for x in text_chunks),default=box[0]+20)
                edges.append((labelright+firstleft)/2)
            edges.extend((a+b)/2 for a,b in zip(centers,centers[1:]));edges.append(box[2]+.5)
            table=grid_table(selected,box,edges,'table-'+cap['caption_id'],cap['page'])
            if table:
                table['_anchor_caption']=cap['caption_id'];candidates.append((min(abs(box[3]-cb[1]),abs(box[1]-cb[3])),table))
        if candidates:out.append(min(candidates,key=lambda x:x[0])[1])
    # Associate all candidates globally using width and x-overlap, not vertical
    # distance alone. A narrow neighboring table cannot steal a wide caption.
    pairs=[]
    for ti,t in enumerate(out):
        tb=t['bbox'];tw=tb[2]-tb[0]
        for ci,c in enumerate(caps):
            if c['type']!='table':continue
            cb=c['bbox'];cw=cb[2]-cb[0]
            ov=overlap_x(tb,cb)/max(1,min(tw,cw));gap=min(abs(tb[1]-cb[3]),abs(tb[3]-cb[1]))
            if ov<.5 or gap>110:continue
            score=gap+50*abs(math.log(max(1,tw)/max(1,cw)))+30*(1-ov)
            if t.get('_anchor_caption')==c['caption_id']:score-=100
            pairs.append((score,ti,ci))
    used_t=set();used_c=set()
    for score,ti,ci in sorted(pairs):
        if ti in used_t or ci in used_c:continue
        used_t.add(ti);used_c.add(ci);t=out[ti];c=caps[ci]
        t.update(caption=c['text'],caption_bbox=c['bbox'],caption_evidence_ids=c['evidence_ids'],number=c['number'])
    for t in out:
        ids=[]
        for b in blocks:
            if b['raw_text'].strip() and b['kind'] not in ('header','footer','watermark','caption') and inside(b,t['bbox'],1):b['kind']='table';ids.append(b['block_id'])
        t['evidence_ids']=list(dict.fromkeys(ids+t['caption_evidence_ids']));t.pop('_anchor_caption',None)
        if not t['caption']:warnings.append('p%d: table caption unresolved'%t['page'])
    for c in caps:
        if c['type']=='table' and not any(c['caption_id'] in t['table_id'] or c['evidence_ids'][0] in t['caption_evidence_ids'] for t in out):warnings.append('p%d: table %s detected but structure unparsed'%(c['page'],c['number']))
    return out

def references(blocks):
    heads=[b for b in blocks if re.fullmatch(r'(?:references|bibliography|参考文献)',clean(b['raw_text']),re.I) and b['kind'] not in ('header','footer')]
    if not heads:return []
    start=min(heads,key=lambda b:(b['page'],b['order']))
    selected=[b for b in blocks if (b['page'],b['order'])>(start['page'],start['order']) and b['kind'] not in ('header','footer','watermark','figure','figure_text','caption','table')]
    refs=[];cur=None
    for b in selected:
        t=b['raw_text'].strip()
        if not t:continue
        if re.match(r'^(?:S\d+[.]?\s|\d+[.]\s+)',t) and b.get('_heading') and b['page']>start['page']:
            if cur:refs.append(cur);cur=None
            break
        if END_SECTIONS.match(clean(t)) and len(t)<100:
            if cur:refs.append(cur);cur=None
            break
        m=re.match(r'^\s*\[\s*(\d+)\s*\]\s*(.*)',t,re.S)
        if m:
            if cur:refs.append(cur)
            cur={'ref_id':int(m.group(1)),'text':t,'page':b['page'],'bbox':list(b['bbox']),'evidence_ids':[b['block_id']],'locators':[{'page':b['page'],'bbox':b['bbox'],'block_id':b['block_id']}],'status':'extracted'}
            b['kind']='reference';b.pop('_heading',None)
        elif cur:
            # No artificial termination at a bold author or a title-like phrase.
            if b['page']>cur['page']+1:break
            cur['text']+=' '+t;cur['evidence_ids'].append(b['block_id']);cur['locators'].append({'page':b['page'],'bbox':b['bbox'],'block_id':b['block_id']})
            if b['page']==cur['page']:cur['bbox']=union([cur['bbox'],b['bbox']])
            b['kind']='reference';b.pop('_heading',None)
    if cur:refs.append(cur)
    return sorted(refs,key=lambda r:r['ref_id'])

def footnotes(blocks,body_font,metas):
    out=[]
    for page in sorted({b['page'] for b in blocks}):
        width,height=metas[page-1][:2]
        eligible=[b for b in blocks if b['page']==page and b['kind'] in ('body','formula') and b['bbox'][1]>.72*height and b['raw_text'].strip()]
        bycol=defaultdict(list)
        for b in eligible:bycol[b.get('column',0)].append(b)
        for col,bs in bycol.items():
            active=None;prev=None
            for b in sorted(bs,key=lambda b:(b['bbox'][1],b['bbox'][0])):
                t=b['raw_text'].strip();small=bool(b['font_size'] and body_font and b['font_size']<body_font*.91)
                marker=re.match(r'^(?:[∗*†‡§]|\d{1,2}\s*(?=https?://|[A-Z]))',t)
                url=bool(re.search(r'https?://',t))
                start=bool(marker and (small or url))
                continuation=active is not None and small and prev is not None and 0<=b['bbox'][1]-prev['bbox'][3]<7
                if start:
                    active={'page':page,'bbox':list(b['bbox']),'text':t,'evidence_ids':[b['block_id']]};out.append(active)
                elif continuation:
                    active['text']+=' '+t;active['bbox']=union([active['bbox'],b['bbox']]);active['evidence_ids'].append(b['block_id'])
                else:active=None
                if start or continuation:
                    b['kind']='footnote';b.pop('_heading',None)
                prev=b
    return out

def metadata(blocks,body_font):
    result={'title':None,'authors':None,'affiliations':None,'abstract':None,'evidence_ids':[],'field_evidence_ids':{},'field_status':{}}
    p1=sorted([b for b in blocks if b['page']==1 and b['raw_text'].strip() and b['kind'] not in ('header','footer','watermark','figure')],key=lambda b:(b['bbox'][1],b['bbox'][0]))
    if not p1:return result
    body_start=min((b['bbox'][1] for b in p1 if re.fullmatch(r'abstract|摘\s*要',clean(b['raw_text']),re.I)),default=700 if sum(len(CJK.findall(b['raw_text'])) for b in p1)>20 else 350)
    top=[b for b in p1 if b['bbox'][1]<body_start and b['bbox'][1]>35]
    cjk_title=[b for b in top if len(CJK.findall(b['raw_text']))>=10 and not re.search(r'学院|姓名|专业|导师|大学|学位论文|学号|代\s*码|申请号',re.sub(r'\s+','',b['raw_text']))]
    if cjk_title:
        best=max(cjk_title,key=lambda b:len(CJK.findall(b['raw_text'])))
        title=[best]
        following=[b for b in p1 if 0<=b['bbox'][1]-best['bbox'][3]<28 and len(clean(b['raw_text']))<8 and CJK.search(b['raw_text'])]
        title+=following[:1]
    else:
        candidates=[b for b in top if len(b['raw_text'])>=18 and not re.search(r'@|submitted to|for the degree|supervisor',b['raw_text'],re.I)]
        if candidates:
            maximum=max(b['font_size'] for b in candidates)
            title=[b for b in candidates if maximum and b['font_size']>=maximum-.6]
            if not title:title=candidates[:1]
        else:title=[]
    def assign(field,bs,text=None):
        if not bs:return
        result[field]=text if text is not None else join(bs)
        result['field_evidence_ids'][field]=[b['block_id'] for b in bs]
        result['field_status'][field]='extracted'
    if title:
        raw=join(title)
        normalized=re.sub(r'[\ue000-\uf8ff]','',clean(raw)).strip()
        assign('title',title,normalized)
        if re.search(r'[\ue000-\uf8ff]',raw):result['field_status']['title']='needs_review'
        bottom=max(b['bbox'][3] for b in title)
        author_band=[b for b in p1 if bottom+1<b['bbox'][1]<body_start-3 and b not in title]
        if not cjk_title:
            author_band=[b for b in author_band if not re.search(r'@|univer|institute|laborator|company|college|department|tech\b|corp|inc\b|ltd\b|research|center|centre|school|academy|\{',b['raw_text'],re.I)]
            first_y=min((b['bbox'][1] for b in author_band),default=0)
            author_band=[b for b in author_band if b['bbox'][1]<first_y+32 and re.search(r'[A-Za-z]{2}',b['raw_text'])]
            assign('authors',author_band)
        else:
            for g in rows([b for b in p1 if b['bbox'][1]>bottom]):
                text=join(g['items'])
                if re.search(r'作\s*者\s*姓\s*名',text):
                    assign('authors',g['items'],re.sub(r'[\ue000-\uf8ff]','',re.sub(r'作\s*者\s*姓\s*名|[:：]','',clean(text))).strip());break
        affiliations=[b for b in p1 if bottom<b['bbox'][1]<body_start and re.search(r'univer|institute|laborator|company|college|department|tech\b|corp|inc\b|ltd\b|research|center|centre|school|academy|学院',b['raw_text'],re.I)]
        assign('affiliations',affiliations)
    # Abstracts can span pages and can follow a scanned thesis cover.
    abs_heads=[b for b in blocks if b['page']<=10 and b['kind'] not in ('header','footer','watermark') and ((b.get('_heading') and re.fullmatch(r'abstract|摘要|summary',b['_heading']['title'],re.I)) or re.fullmatch(r'abstract|摘\s*要|summary',clean(b['raw_text']),re.I))]
    abs_heads=[b for b in abs_heads if b['page']==1 or b['bbox'][1]>110]
    if abs_heads:
        head=min(abs_heads,key=lambda b:(b['page'],b['order']));selected=[]
        for b in blocks:
            if (b['page'],b['order'])<=(head['page'],head['order']):continue
            if b['page']>head['page']+3:break
            t=clean(b['raw_text'])
            if b['kind'] in ('header','footer','watermark','figure','figure_text','caption','table','reference','footnote'):continue
            if head['page']==1 and b['page']==1 and b.get('column')!=head.get('column') and not b.get('wide'):continue
            if re.match(r'^(?:key\s*words|关键词|\d+[.]?\s+Introduction|abstract$|目\s*录)',t,re.I):break
            if b['kind']=='heading' and not b.get('_heading'):continue
            if b.get('_heading') and not b['_heading']['number'] and re.fullmatch(r'摘要|abstract',b['_heading']['title'],re.I):
                if b['page']>head['page'] and not CJK.search(b['_heading']['title']):break
                continue
            if b.get('_heading') and b['_heading']['number']:break
            if t:selected.append(b)
        assign('abstract',[head]+selected,join(selected))
    for field in ['title','authors','affiliations','abstract']:
        if result[field] is None:result['field_status'][field]='unknown'
    result['evidence_ids']=list(dict.fromkeys(b for ids in result['field_evidence_ids'].values() for b in ids))
    return result

def algorithms(blocks):
    objects=[]
    for b in blocks:
        info=label_info(b)
        if not info or info['type']!='algorithm':continue
        bb=b['bbox'];right=bb[2] if bb[2]-bb[0]>170 else bb[0]+245
        candidates=[x for x in blocks if x['page']==b['page'] and x['bbox'][0]>=bb[0]-3 and x['bbox'][2]<=right+10 and bb[1]-2<=x['bbox'][1]<=bb[3]+260 and x['raw_text'].strip() and x['kind'] not in ('table','header','footer','watermark','figure','figure_text','caption')]
        gs=rows(candidates);chosen=[];started=False
        for g in gs:
            if not started and not any(x is b for x in g['items']):continue
            started=True;chosen.append(g)
            text=clean(join(g['items']))
            if re.match(r'^end\s+(?:for|while|if)\b',text,re.I):break
        if not chosen:continue
        lines=[]
        for g in chosen:
            ids=[x['block_id'] for x in g['items']]
            lines.append({'raw_text':join(g['items']),'bbox':g['bbox'],'indent_x':round(g['bbox'][0]-bb[0],1),'evidence_ids':ids})
            for x in g['items']:x['kind']='algorithm'
        objects.append({'algorithm_id':'algorithm-'+b['block_id'],'number':info['number'],'page':b['page'],'bbox':union([g['bbox'] for g in chosen]),'raw_text':'\n'.join(x['raw_text'] for x in lines),'lines':lines,'evidence_ids':[i for l in lines for i in l['evidence_ids']],'status':'needs_review','warnings':['Pseudocode is linearized; use the rendered source to verify arrows, superscripts and indentation.']})
    return objects

def formulas(blocks):
    seeds=[]
    for b in blocks:
        if b['kind'] not in ('body','formula'):continue
        t=b['raw_text'].strip()
        if not t or b['bbox'][1]<200 and b['page']==1:continue
        words=re.findall(r'[A-Za-z]{2,}',clean(t))
        prose_math=len(words)>=5 and re.search(r'\b(?:is|are|the|where|with|for|and|in|we|defined|using|parameters|set|by)\b',clean(t),re.I)
        if len(CJK.findall(t))>4 or prose_math:
            b['kind']='body';continue
        fonts=' '.join(s.get('font','') for s in b.get('spans',[])) or b.get('font_name','')
        mathfont=bool(re.search(r'cmmi|cmsy|cmex|math|symbol',fonts,re.I))
        symbols=len(re.findall(r'[=∑∫√∀∈≤≥±λσℓ]',t))
        numbered=bool(re.fullmatch(r'\(\s*\d+(?:[.．-]\d+)*\s*\)',t))
        if (mathfont and len(words)<5) or (symbols>=1 and len(t)<100) or numbered:
            seeds.append(b)
        else:b['kind']='body'
    groups=[]
    for b in sorted(seeds,key=lambda b:(b['page'],b.get('column',0),b['bbox'][1],b['bbox'][0])):
        target=None
        for g in reversed(groups[-8:]):
            if g['page']!=b['page'] or g['column']!=b.get('column',0):continue
            gap=b['bbox'][1]-g['bbox'][3]
            # Separate displayed equations across intervening prose.
            barriers=[x for x in blocks if x['page']==b['page'] and x.get('column',0)==g['column'] and x['kind']=='body' and len(x['raw_text'])>55 and g['bbox'][3]<x['bbox'][1]<b['bbox'][1]]
            if gap<=12 and gap>=-35 and not barriers:target=g;break
        if target:target['items'].append(b);target['bbox']=union([target['bbox'],b['bbox']])
        else:groups.append({'page':b['page'],'column':b.get('column',0),'bbox':list(b['bbox']),'items':[b]})
    out=[]
    for g in groups:
        if len(g['items'])==1 and re.fullmatch(r'\(\d+\)',g['items'][0]['raw_text'].strip()):continue
        # Include short fraction terms / alignment pieces already within the
        # displayed formula region, but never fetch text from another engine.
        for b in blocks:
            if b not in g['items'] and b['page']==g['page'] and b['kind']=='body' and inside(b,g['bbox'],1) and len(b['raw_text'])<60:g['items'].append(b)
        lines=rows(g['items'],2.5);text='\n'.join(join(x['items']) for x in lines)
        nums=[re.sub(r'[()\s]','',b['raw_text']) for b in g['items'] if re.fullmatch(r'\(\s*\d+(?:[.．-]\d+)*\s*\)',b['raw_text'].strip())]
        ids=[b['block_id'] for line in lines for b in line['items']]
        tokens=[]
        for b in g['items']:
            b['kind']='formula'
            for s in b.get('spans',[]):tokens.append({'text':s.get('text',''),'bbox':s['bbox'],'font':s.get('font',''),'size':s.get('size'),'superscript':bool(s.get('flags',0)&1),'evidence_id':b['block_id']})
        out.append({'formula_id':'eq-'+ids[0],'page':g['page'],'bbox':union([b['bbox'] for b in g['items']]),'raw_text':text,'normalized_text':clean(text),'number':nums[0] if len(set(nums))==1 else None,'numbers':list(dict.fromkeys(nums)),'tokens':tokens,'evidence_ids':ids,'confidence':'low','status':'needs_review','warnings':['Text-layer glyphs and 2D math layout require visual verification; raw_text is not LaTeX.']})
    return out

def quality(blocks,caps,refs,meta,tables_out,formulas_out,algorithms_out,engine,warnings):
    if not refs and any(re.fullmatch(r'参考文献|References',clean(b['raw_text']),re.I) for b in blocks):warnings.append('reference section detected but references unparsed')
    if meta['field_status'].get('title')=='needs_review':warnings.append('metadata title contains unverified source glyphs; normalized title needs_review')
    for k in ['title','authors','abstract']:
        if meta.get(k) is None:warnings.append('metadata.%s unknown: not recovered from source'%k)
    if formulas_out:warnings.append('%d formula regions need visual verification; previews preserve the source layout'%len(formulas_out))
    if algorithms_out:warnings.append('%d algorithm regions are linearized and need visual verification'%len(algorithms_out))
    if engine=='pdftotext' and any(c['type']=='figure' for c in caps):warnings.append('figure captions extracted; figure bounding boxes unsupported by pdftotext')
    if any(re.search(r'[\ue000-\uf8ff]|[\x00-\x08\x0b\x0c\x0e-\x1f]',b['raw_text']) for b in blocks):warnings.append('unmapped or control glyphs remain in evidence; consult source previews')
    return list(dict.fromkeys(warnings))



