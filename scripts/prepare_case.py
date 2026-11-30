#!/usr/bin/env python3
"""Resolve actual local case inputs and record dependencies, without editing inputs."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

KEYS={'pdf','paper','paper_path','file','file_path','input','input_path','material','document','pdf_path','source','source_path','path'}
TASK_KEYS=('task','prompt','instruction','question','description')

def pdf_candidates(obj):
    if isinstance(obj,dict):
        for k,v in obj.items():
            if k.lower() in KEYS and isinstance(v,str) and v.lower().endswith('.pdf'):yield v
            if isinstance(v,(dict,list)):yield from pdf_candidates(v)
    elif isinstance(obj,list):
        for v in obj:
            if isinstance(v,str) and v.lower().endswith('.pdf'):yield v
            else:yield from pdf_candidates(v)

def _looks_supplemental(path):
    name=Path(path).name.lower()
    return bool(re.search(r'(^|[-_])supp|appendix|appendices|supplementary|si[-_0-9]',name))

def resolve(case,input_dir,maps):
    """Return (primary_material, attempts, all_materials, multiple).

    Primary material choice: the first valid path declared by case.json;
    when nothing is declared, the largest .pdf in input_dir excluding names
    that look like supplements/appendices. Never raises for multiple PDFs:
    every path is recorded in the context so the caller can inspect them.
    """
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
    declared=list(found.values())
    if not found:
        # No usable declaration: scan the input directory instead of dying.
        scanned=sorted((p for p in Path(input_dir).iterdir() if p.is_file() and p.suffix.lower()=='.pdf'),key=lambda p:-p.stat().st_size)
        for p in scanned:
            key=str(p.resolve());found[key]={'pdf_path':key,'original_pdf_path':str(p),'resolution':'input_dir_scan'}
        if not found:
            raise FileNotFoundError('no declared PDF exists and input_dir contains no .pdf; use --path-map OLD=NEW or --pdf; attempts='+json.dumps(attempts,ensure_ascii=False))
    materials=list(found.values())
    multiple=len(materials)>1
    if not multiple:
        primary=materials[0]
    elif declared:
        primary=declared[0]
        for extra in [m for m in materials if m is not primary]:
            attempts.append({'original':extra['original_pdf_path'],'status':'multiple_pdfs; kept in pdf_paths'})
    else:
        non_supp=[m for m in materials if not _looks_supplemental(m['pdf_path'])]
        pool=non_supp or materials
        primary=max(pool,key=lambda m:Path(m['pdf_path']).stat().st_size)
        for extra in [m for m in materials if m is not primary]:
            attempts.append({'original':extra['original_pdf_path'],'status':'multiple_pdfs; kept in pdf_paths'})
    return primary,attempts,materials,multiple

def read_task(inp,case):
    """task.md first; fall back to common case.json keys; honest 'missing'."""
    task_path=inp/'task.md'
    if task_path.is_file():
        return task_path.read_text(encoding='utf-8-sig'),'task.md'
    lower={k.lower():k for k in case if isinstance(k,str)}
    for key in TASK_KEYS:
        actual=lower.get(key)
        if actual and isinstance(case.get(actual),str) and case[actual].strip():
            return case[actual],'case.json:'+actual
    return '','missing'

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',default='/input');ap.add_argument('--work',default='/app/work');ap.add_argument('--output',default='/app/output')
    ap.add_argument('--path-map',action='append',default=[]);ap.add_argument('--pdf')
    args=ap.parse_args();inp=Path(args.input).resolve();work=Path(args.work).resolve();output=Path(args.output).resolve()
    work.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    try:
        case=json.loads((inp/'case.json').read_text(encoding='utf-8-sig'))
        task,task_source=read_task(inp,case)
        maps=[]
        for v in args.path_map:
            if '=' not in v:raise ValueError('--path-map requires OLD=NEW')
            maps.append(tuple(v.split('=',1)))
        if args.pdf:
            p=Path(args.pdf).resolve()
            if not p.is_file():raise FileNotFoundError(str(p))
            material={'pdf_path':str(p),'original_pdf_path':None,'resolution':'explicit_pdf'};attempts=[];materials=[material];multiple=False
        else:material,attempts,materials,multiple=resolve(case,inp,maps)
        pymupdf=None
        try:
            import pymupdf as pm
            pymupdf=list(pm.version)
        except ImportError:
            try:
                import fitz as pm
                pymupdf=list(pm.version)
            except ImportError:pass
        context={'status':'ready','case_id':case.get('case_id'),'case_path':str(inp/'case.json'),'task_path':str(inp/'task.md'),'task_source':task_source,'input_dir':str(inp),'work_dir':str(work),'output_dir':str(output),**material,'pdf_paths':[m['pdf_path'] for m in materials],'multiple_pdfs_detected':multiple,'resolution_attempts':attempts,'output_contract':case.get('output_contract'),'task':task,'runtime':{'python':sys.version,'executable':sys.executable,'pymupdf':pymupdf,'tools':{k:shutil.which(k) for k in ['pdftotext','pdfinfo','pdftoppm','tesseract']}}}
        (work/'case_context.json').write_text(json.dumps(context,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(context,ensure_ascii=False,indent=2));return 0
    except Exception as exc:
        result={'case_id':None,'status':'failed','error':'input_resolution_failed','uncertainty':[str(exc)],'sources':[],'evidence':[],'change_log':['prepare_case.py could not resolve actual inputs']}
        (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False));return 1
if __name__=='__main__':raise SystemExit(main())
