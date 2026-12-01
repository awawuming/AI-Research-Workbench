"""Isolated Linux acceptance run. Never connects to or modifies a user database.

Install requirements-acceptance.txt in addition to fast-parser backend dependencies,
and run npm ci / npm run build / npx playwright install chromium in frontend first.
"""
import getpass
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from textwrap import dedent
import urllib.request

import pgserver
import psycopg
import yaml

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
ARTIFACTS = Path(os.environ.get('ARW_ARTIFACTS_DIR', ROOT / '.artifacts/browser'))
ARTIFACTS.mkdir(parents=True, exist_ok=True)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


with TemporaryDirectory(prefix='arw-browser-acceptance-') as temporary:
    scratch = Path(temporary)
    bins = Path(pgserver.__file__).parent / 'pginstall/bin'
    pgdata = scratch / 'postgres'
    pg_port, api_port, web_port, embedding_port = [free_port() for _ in range(4)]
    subprocess.run([str(bins / 'initdb'), '-D', str(pgdata), '-A', 'trust'], check=True, stdout=subprocess.DEVNULL)
    pglog = (ARTIFACTS / 'postgres.log').open('w')
    pg = subprocess.Popen([str(bins / 'postgres'), '-D', str(pgdata), '-k', '', '-h', '127.0.0.1', '-p', str(pg_port)], stdout=pglog, stderr=pglog)
    api = None
    try:
        for _ in range(100):
            if pg.poll() is not None:
                raise RuntimeError('Isolated PostgreSQL did not start; no existing database will be used')
            try:
                connection = psycopg.connect(host='127.0.0.1', port=pg_port, user=getpass.getuser(), dbname='postgres', autocommit=True)
                break
            except psycopg.OperationalError:
                time.sleep(.1)
        else:
            raise RuntimeError('Isolated PostgreSQL startup timed out')
        with connection:
            actual = connection.execute("SELECT current_setting('data_directory')").fetchone()[0]
            if Path(actual).resolve() != pgdata.resolve():
                raise RuntimeError('Refusing to use a PostgreSQL instance outside the temporary test directory')
            connection.execute("CREATE ROLE arw LOGIN SUPERUSER PASSWORD 'arw'")
            connection.execute('CREATE DATABASE arw_acceptance OWNER arw')
        providers = scratch / 'providers.yaml'
        providers.write_text(yaml.safe_dump({'active_chat': 'ollama-local', 'active_embedding': 'ollama-local', 'providers': {
            'ollama-local': {'base_url': f'http://127.0.0.1:{embedding_port}/v1', 'api_key': 'test-only', 'model': 'bge-m3', 'kind': 'embedding'}}}))
        env = {**os.environ, 'ARW_DATABASE_URL': f'postgresql+psycopg://arw:arw@127.0.0.1:{pg_port}/arw_acceptance',
            'ARW_DATA_DIR': str(scratch / 'data'), 'ARW_WORKER_ENABLED': 'false', 'PYTHONPATH': str(BACKEND),
            'ARW_PROVIDERS_FILE': str(providers), 'ARW_ARTIFACTS_DIR': str(ARTIFACTS),
            'ARW_BROWSER_WEB_PORT': str(web_port), 'ARW_BROWSER_API_PORT': str(api_port), 'ARW_BROWSER_EMBEDDING_PORT': str(embedding_port)}
        subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=BACKEND, env=env, check=True, stdout=subprocess.DEVNULL)
        seed=r'''
        import pymupdf
        from app.core.db import SessionLocal
        from app.domain.models import ResearchWorkspace,Paper,PaperMetadata
        from app.modules.documents.service import import_file
        from app.modules.parsing.service import run_parse_job
        from app.modules.jobs import runner
        from app.adapters import model_adapter
        from types import SimpleNamespace
        model_adapter.embed=lambda texts,**kw:[[1.0]+[0.0]*1023 for _ in texts]
        def pdf(title,source=False):
         doc=pymupdf.open();p=doc.new_page()
         p.insert_text((60,60),title,fontsize=18)
         p.insert_textbox(pymupdf.Rect(60,100,530,650),
           ('Quilting delta retrieval uses attention [1].\n' if source else 'Quilting attention improves robust visual representations.\n')+
           'We compare attention methods under matched data conditions.\n' * 12,fontsize=11)
         p=doc.new_page();p.insert_text((60,60),'2. Experiments',fontsize=15)
         p.insert_textbox(pymupdf.Rect(60,100,530,650),'Evaluation measures retrieval accuracy and representation quality.\n'*20,fontsize=11)
         p=doc.new_page();p.insert_text((60,60),'References',fontsize=16)
         p.insert_text((60,100),'[1] A. Author. Quilting Attention Methods. doi:10.1000/quilting',fontsize=10)
         result=doc.tobytes();doc.close();return result
        with SessionLocal() as db:
         ws=ResearchWorkspace(name='Browser acceptance');db.add(ws);db.flush()
         for title,source in [('Source Research Paper',True),('Quilting Attention Methods',False),('Third Vision Paper',False)]:
          item=import_file(db,ws.id,title+'.pdf',pdf(title,source))
          paper=db.get(Paper,item.paper_id);paper.display_title=title
          if title=='Quilting Attention Methods':paper.doi='10.1000/quilting'
          db.add(PaperMetadata(paper_id=paper.id,title=title,authors=[]));db.commit()
          run_parse_job(db,SimpleNamespace(entity_id=paper.id,payload={}),lambda *a:None)
         runner._default_handlers()
         while runner.run_one(db):pass
        '''
        subprocess.run([sys.executable, '-c', dedent(seed)], cwd=BACKEND, env=env, check=True, stdout=subprocess.DEVNULL)
        log = (ARTIFACTS / 'api.log').open('w')
        api = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(api_port)], cwd=BACKEND, env=env, stdout=log, stderr=log)
        for _ in range(100):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{api_port}/api/v1/health', timeout=1)
                break
            except Exception:
                time.sleep(.1)
        else:
            raise RuntimeError('Acceptance API startup timed out')
        result = subprocess.run(['node', str(ROOT / 'frontend/e2e/acceptance.cjs')], env=env)
        if result.returncode:
            raise SystemExit(result.returncode)
    finally:
        if api:
            api.terminate(); api.wait(timeout=10)
        pg.terminate(); pg.wait(timeout=10)
