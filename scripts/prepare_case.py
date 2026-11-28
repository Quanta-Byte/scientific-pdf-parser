#!/usr/bin/env python3
"""Resolve actual local case inputs and record dependencies, without editing inputs."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

KEYS={'pdf','paper','paper_path','file','file_path','input','input_path','material','document','pdf_path','source','source_path','path'}
def pdf_candidates(obj):
    if isinstance(obj,dict):
        for k,v in obj.items():
            if k.lower() in KEYS and isinstance(v,str) and v.lower().endswith('.pdf'):yield v
            if isinstance(v,(dict,list)):yield from pdf_candidates(v)
    elif isinstance(obj,list):
        for v in obj:
            if isinstance(v,str) and v.lower().endswith('.pdf'):yield v
            else:yield from pdf_candidates(v)

def resolve(case,input_dir,maps):
    attempts=[];found={}
    for original in pdf_candidates(case):
        if original.startswith(('http://','https://')):
            attempts.append({'original':original,'status':'remote_url_not_downloaded'});continue
        candidates=[(Path(original),'declared_path')]
        norm=original.replace('\\','/')
        for old,new in sorted(maps,key=lambda m:-len(m[0])):
            old=old.replace('\\','/').rstrip('/')
            if norm==old or norm.startswith(old+'/'):candidates.append((Path(new)/norm[len(old):].lstrip('/'),'explicit_path_map'))
        if norm.startswith('/input/'):candidates.append((input_dir/norm[len('/input/'):],'input_directory_map'))
        if not Path(original).is_absolute():candidates.append((input_dir/original,'relative_to_case'))
        for path,reason in candidates:
            if path.is_file():
                key=str(path.resolve());found[key]={'pdf_path':key,'original_pdf_path':original,'resolution':reason};break
        else:attempts.append({'original':original,'status':'not_found'})
    if len(found)>1:raise ValueError('multiple material PDFs; select one explicitly with --pdf')
    if found:return next(iter(found.values())),attempts
    raise FileNotFoundError('no declared PDF exists; use --path-map OLD=NEW or --pdf; attempts='+json.dumps(attempts,ensure_ascii=False))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',default='/input');ap.add_argument('--work',default='/app/work');ap.add_argument('--output',default='/app/output')
    ap.add_argument('--path-map',action='append',default=[]);ap.add_argument('--pdf')
    args=ap.parse_args();inp=Path(args.input).resolve();work=Path(args.work).resolve();output=Path(args.output).resolve()
    work.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    try:
        case=json.loads((inp/'case.json').read_text(encoding='utf-8-sig'))
        task=(inp/'task.md').read_text(encoding='utf-8-sig')
        maps=[]
        for v in args.path_map:
            if '=' not in v:raise ValueError('--path-map requires OLD=NEW')
            maps.append(tuple(v.split('=',1)))
        if args.pdf:
            p=Path(args.pdf).resolve()
            if not p.is_file():raise FileNotFoundError(str(p))
            material={'pdf_path':str(p),'original_pdf_path':None,'resolution':'explicit_pdf'};attempts=[]
        else:material,attempts=resolve(case,inp,maps)
        pymupdf=None
        try:
            import pymupdf as pm
            pymupdf=list(pm.version)
        except ImportError:
            try:
                import fitz as pm
                pymupdf=list(pm.version)
            except ImportError:pass
        context={'status':'ready','case_id':case.get('case_id'),'case_path':str(inp/'case.json'),'task_path':str(inp/'task.md'),'input_dir':str(inp),'work_dir':str(work),'output_dir':str(output),**material,'resolution_attempts':attempts,'output_contract':case.get('output_contract'),'task':task,'runtime':{'python':sys.version,'executable':sys.executable,'pymupdf':pymupdf,'tools':{k:shutil.which(k) for k in ['pdftotext','pdfinfo','pdftoppm','tesseract']}}}
        (work/'case_context.json').write_text(json.dumps(context,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(context,ensure_ascii=False,indent=2));return 0
    except Exception as exc:
        result={'case_id':None,'status':'failed','error':'input_resolution_failed','uncertainty':[str(exc)],'sources':[],'evidence':[],'change_log':['prepare_case.py could not resolve actual inputs']}
        (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False));return 1
if __name__=='__main__':raise SystemExit(main())
