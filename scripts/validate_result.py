#!/usr/bin/env python3
"""Validate output types, locators, references and retained preview artifacts."""
import argparse
import json
from pathlib import Path
import re

def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def validate(result,case):
    errors=[];notes=[]
    schema=case.get('output_contract',{})
    types={'string':str,'array':list,'object':dict,'integer':int,'number':(int,float),'boolean':bool,'null':type(None)}
    def check(value,spec,path):
        if not isinstance(spec,dict):return
        typ=spec.get('type')
        valid=lambda t:t not in types or isinstance(value,types[t]) and (t not in ('number','integer') or not isinstance(value,bool))
        if typ and not (any(valid(t) for t in typ) if isinstance(typ,list) else valid(typ)):
            errors.append('%s: expected %s, got %s'%(path,typ,type(value).__name__));return
        if isinstance(value,dict):
            for k in spec.get('required',[]):
                if k not in value:errors.append('%s.%s missing'%(path,k))
            for k,v in spec.get('properties',{}).items():
                if k in value:check(value[k],v,path+'.'+k)
        if isinstance(value,list) and isinstance(spec.get('items'),dict):
            for i,v in enumerate(value):check(v,spec['items'],path+'[%d]'%i)
    check(result,schema,'result')
    for key in ['case_id','status','evidence','uncertainty','change_log']:
        if key not in result:errors.append('missing '+key)
    if result.get('case_id')!=case.get('case_id'):errors.append('case_id mismatch')
    if result.get('status')=='failed':notes.append('parser or assembly failed; inspect uncertainty')
    ids={};pages={p['page']:p for p in result.get('pages',[])}
    for e in result.get('evidence',[]):
        bid=e.get('block_id');page=e.get('page');bb=e.get('bbox')
        if not bid or bid in ids:errors.append('empty/duplicate block_id '+str(bid))
        ids[bid]=e
        if not isinstance(page,int) or page<1 or page>result.get('num_pages',0):errors.append('invalid evidence page '+str(bid))
        if not isinstance(bb,list) or len(bb)!=4 or not all(isinstance(v,(int,float)) for v in bb) or bb[2]<bb[0] or bb[3]<bb[1]:errors.append('invalid bbox '+str(bid))
        if isinstance(bid,str) and re.match(r'p\d+-b',bid) and not bid.startswith('p%s-'%page):errors.append('block_id/page mismatch '+bid)
    refs=0
    def walk(obj,path):
        nonlocal refs
        if isinstance(obj,dict):
            if 'evidence_ids' in obj:
                for bid in obj['evidence_ids']:
                    refs+=1
                    if bid not in ids:errors.append('%s: unresolved %s'%(path,bid))
                if 'page' in obj and obj['evidence_ids']:
                    source_pages={ids[b]['page'] for b in obj['evidence_ids'] if b in ids}
                    if obj['page'] not in source_pages:errors.append(path+': page not in cited evidence')
            if 'preview' in obj and not Path(obj['preview']).is_file():errors.append(path+': preview missing')
            for k,v in obj.items():
                if k not in ('evidence','pages'):walk(v,path+'.'+k)
        elif isinstance(obj,list):
            for i,v in enumerate(obj):walk(v,path+'[%d]'%i)
    walk(result,'result')
    # field_evidence: evidence_ids are already resolved by the generic walk;
    # additionally every source page must be a real page of the document.
    fe=result.get('field_evidence',{})
    if fe is None:fe={}
    if not isinstance(fe,dict):
        errors.append('field_evidence must be an object')
    else:
        for name,ev in fe.items():
            if not isinstance(ev,dict):
                errors.append('field_evidence.%s must be an object'%name);continue
            for sp in ev.get('source_pages',[]):
                if not isinstance(sp,int) or sp<1 or sp>result.get('num_pages',0):
                    errors.append('field_evidence.%s: invalid source page %r'%(name,sp))
    return {'ok':not errors,'errors':errors,'notes':notes,'evidence_count':len(ids),'references_checked':refs,'status':result.get('status')}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--result',required=True);ap.add_argument('--case',required=True);ap.add_argument('--out');args=ap.parse_args()
    try:report=validate(load(args.result),load(args.case))
    except Exception as exc:report={'ok':False,'errors':[str(exc)]}
    text=json.dumps(report,ensure_ascii=False,indent=2);print(text)
    if args.out:Path(args.out).write_text(text,encoding='utf-8')
    return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
