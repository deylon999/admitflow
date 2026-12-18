"""Separate worker process. Production cannot execute unattested adapters."""
import argparse
import hashlib
import json
import logging
import math
import multiprocessing
import os
from pathlib import Path
try:
    import resource
except ImportError:  # Windows has no POSIX address-space limits.
    resource = None
import tempfile
import time
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.admissions import Source
from app.core.config import Settings
from app.core.database import make_engine
from app.operations.jobs import LostLease, claim, clock, complete, fail, guard_lease, renew
from app.operations.observability import beat, log_event
from app.sources.contracts import AdapterError
from app.sources.fetcher import FetchError, Fetcher, FetchPolicy, FetchResult
from app.sources.publishing import FETCH_CODES, binding_from_db, publish
from app.sources.registry import PRODUCTION_REGISTRY, runtime_registry
from app.sources.storage import RawStore, StorageError
from app.sources.validation import Quarantined


class FetchMetadata(BaseModel):
    model_config=ConfigDict(extra='forbid')
    state: Literal['ok']
    url: str = Field(max_length=4096)
    content_type: Literal['text/html','application/json','text/csv','text/plain','application/pdf']
    payload_hash: str = Field(pattern='^[a-f0-9]{64}$')
    fetched_at: AwareDatetime
    charset: str | None = Field(max_length=100)
    byte_count: int = Field(strict=True,ge=1,le=8*1024*1024)


def _private_write(path,body):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as file:
        file.write(body)


def _fetch_child(folder,binding,domains,max_bytes=5*1024*1024):
    # This process only talks to the network: it must not inherit private settings.
    for name in ('SOURCE_IDENTITY_KEY', 'DATABASE_URL', 'AUTH_RATE_KEY', 'SMTP_USERNAME', 'SMTP_PASSWORD'):
        os.environ.pop(name,None)
    folder=Path(folder)
    try:
        result=Fetcher(FetchPolicy(domains=domains,max_bytes=max_bytes)).fetch(binding.url)
        metadata=FetchMetadata(state='ok',url=result.url,content_type=result.content_type,payload_hash=result.payload_hash,fetched_at=result.fetched_at,charset=result.charset,byte_count=len(result.body))
        _private_write(folder/'payload.bin',result.body)
        message=metadata.model_dump(mode='json')
    except FetchError as error:
        message=dict(state='error',code=error.code,retryAfter=error.retry_after)
    except Exception:
        message=dict(state='error',code='network_error',retryAfter=60)
    try:
        _private_write(folder/'result.writing',json.dumps(message).encode())
        (folder/'result.writing').rename(folder/'result.json')
    except Exception:
        # Parent sees a missing/incomplete envelope, never exception text or raw.
        return


def _read_fetch_result(folder,max_bytes=5*1024*1024):
    try:
        with (folder/'result.json').open('rb') as file:
            payload=file.read(16385)
        if len(payload)>16384:
            raise ValueError()
        message=json.loads(payload)
        if not isinstance(message,dict):
            raise ValueError()
        if message.get('state')=='error':
            if set(message)!={'state','code','retryAfter'} or message['code'] not in FETCH_CODES:
                raise ValueError()
            delay=message['retryAfter']
            if delay is not None and (type(delay) is not int or not 30<=delay<=86400):
                raise ValueError()
            raise FetchError(message['code'],retry_after=delay)
        metadata=FetchMetadata.model_validate(message)
        if metadata.byte_count > max_bytes:
            raise ValueError()
        with (folder/'payload.bin').open('rb') as file:
            body=file.read(max_bytes+1)
        if len(body)!=metadata.byte_count or hashlib.sha256(body).hexdigest()!=metadata.payload_hash:
            raise ValueError()
        return FetchResult(metadata.url,body,metadata.content_type,metadata.payload_hash,metadata.fetched_at,metadata.charset)
    except FetchError:
        raise
    except (OSError,ValueError,TypeError,ValidationError):
        raise FetchError('invalid_headers') from None


def cleanup_fetch_folder(folder):
    incomplete = False
    for name in ('payload.bin','result.writing','result.json'):
        try:
            (folder/name).unlink(missing_ok=True)
        except OSError:
            incomplete = True
    try:
        folder.rmdir()
    except OSError:
        incomplete = True
    if incomplete:
        logging.getLogger('admitflow.worker').warning('fetch_cleanup_incomplete')


def bounded_fetch(binding,domains,*,timeout=50,max_bytes=5*1024*1024):
    # Wait for process exit, not a pipe prefix followed by an unbounded recv.
    if not isinstance(timeout,(int,float)) or not math.isfinite(timeout) or timeout<=0:
        raise ValueError('invalid_fetch_timeout')
    FetchPolicy(domains=domains,max_bytes=max_bytes)  # Validate before spawning a process.
    deadline=time.monotonic()+timeout
    ctx=multiprocessing.get_context('spawn')
    folder=Path(tempfile.mkdtemp(prefix='admitflow-fetch-')).resolve()
    process=ctx.Process(target=_fetch_child,args=(str(folder),binding,domains,max_bytes),daemon=True)
    try:
        process.start()
        process.join(max(0,deadline-time.monotonic()))
        if process.is_alive():
            raise FetchError('timeout',retry_after=60)
        if process.exitcode!=0:
            raise FetchError('network_error',retry_after=60)
        return _read_fetch_result(folder,max_bytes=max_bytes)
    finally:
        try:
            if process.pid is not None:
                if process.is_alive():
                    process.terminate()
                process.join(2)
                if process.is_alive():
                    process.kill()
                    process.join(2)
                if not process.is_alive():
                    process.close()
                else:
                    logging.getLogger('admitflow.worker').warning('fetch_process_cleanup_incomplete')
        except (OSError, ValueError):
            logging.getLogger('admitflow.worker').warning('fetch_process_cleanup_incomplete')
        finally:
            # Only known files in the directory we created; no recursive deletion.
            cleanup_fetch_folder(folder)


def run_once(engine,store,*,registry=PRODUCTION_REGISTRY,fetch=bounded_fetch,now=clock,allow_unattested=False):
    lease=claim(engine,now=now())
    if lease is None:
        return {'state':'idle'}
    started=time.perf_counter()
    def finished(state,**fields):
        log_event('source_run_finished',runId=lease.run_id,sourceId=lease.source_id,attempt=lease.attempt,state=state,durationMs=round((time.perf_counter()-started)*1000),**fields)
    log_event('source_run_started',runId=lease.run_id,sourceId=lease.source_id,attempt=lease.attempt)
    try:
        with Session(engine) as db:
            source=db.get(Source,lease.source_id)
            binding=binding_from_db(db,source)
            adapter=registry.resolve(binding,allow_unattested=allow_unattested)
        raw=fetch(binding,adapter.domains,**({'max_bytes':adapter.max_bytes} if adapter.max_bytes != 5*1024*1024 else {}))
        renew(engine,lease,now=now())
        store.put(raw.body,raw.payload_hash)
        parsed=adapter.parse(raw,binding)
        renew(engine,lease,now=now())
        publish(engine,lease.source_id,parsed,raw,store,registry=registry,allow_unattested=allow_unattested,expected_binding=binding,lease_guard=lambda db:guard_lease(db,lease,now=now()))
        snapshot_id=complete(engine,lease,now=now())
        finished('success',snapshotId=snapshot_id,payloadHash=raw.payload_hash,adapterVersion=binding.adapter_version)
        return {'state':'success','sourceId':lease.source_id}
    except LostLease:
        finished('lost_lease')
        return {'state':'lost_lease','sourceId':lease.source_id}
    except Exception as error:
        if isinstance(error,FetchError):
            code,retry_after=error.code,error.retry_after
        elif isinstance(error,StorageError):
            code=error.code
            retry_after=60 if code in ('raw_lock_timeout','raw_write_failed') else None
        elif isinstance(error,(Quarantined,AdapterError)):
            code,retry_after=error.code,None
        elif isinstance(error,ValidationError):
            code,retry_after='invalid_schema',None
        else:
            code,retry_after='internal_error',60
        try:
            fail(engine,lease,code,retry_after=retry_after,now=now())
        except LostLease:
            finished('lost_lease',code=code)
            return {'state':'lost_lease','sourceId':lease.source_id}
        # Do not log exception strings, URLs, raw bodies or public IDs: stable code and class only.
        finished('failed',code=code,retryAfter=retry_after,errorType=type(error).__name__)
        return {'state':'failed','sourceId':lease.source_id}


def limit_memory():
    # A hostile page can make the HTML parser allocate gigabytes; fail this run, not the host.
    megabytes=int(os.getenv('WORKER_MEMORY_LIMIT_MB','2048'))
    if not 256<=megabytes<=65536:
        raise RuntimeError('WORKER_MEMORY_LIMIT_MB must be between 256 and 65536.')
    if resource is None:
        # Windows development keeps the byte caps below; production still uses POSIX limits.
        return
    resource.setrlimit(resource.RLIMIT_AS,(megabytes*1024*1024,resource.getrlimit(resource.RLIMIT_AS)[1]))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['once','loop'])
    parser.add_argument('--poll-seconds',type=float,default=5)
    args=parser.parse_args(argv)
    if not 1<=args.poll_seconds<=60:
        parser.error('poll-seconds must be between 1 and 60')
    config = Settings.from_env()
    engine=make_engine(config.database_url)
    from app.notifications.delivery import run_once as run_email_once
    from app.notifications.mail import NotificationMailer
    mailer = NotificationMailer(config)
    store=RawStore(os.getenv('RAW_STORE_PATH','./var/raw'))
    worker_id=str(uuid4())
    started_at=clock()
    def heartbeat(state):
        try:
            beat(engine,worker_id,started_at,state)
        except Exception as error:
            # A status write must never stop import work or expose connection details.
            log_event('worker_heartbeat_failed',workerId=worker_id,errorType=type(error).__name__)
    try:
        registry=runtime_registry()
        from app.sources.page_cache import PageFetchCache
        fetch=PageFetchCache(bounded_fetch)
        log_event('worker_started',workerId=worker_id,mode=args.mode)
        heartbeat('started')
        while True:
            try:
                result=run_once(engine,store,registry=registry,fetch=fetch)
            except Exception as error:
                log_event('worker_error',workerId=worker_id,errorType=type(error).__name__)
                result={'state':'worker_error'}
            try:
                delivery_state = run_email_once(engine, mailer)
            except Exception as error:
                log_event('notification_worker_error', errorType=type(error).__name__)
                delivery_state = 'worker_error'
            if delivery_state != 'idle':
                result['notificationDelivery'] = delivery_state
            print(json.dumps(result),flush=True)
            heartbeat(result['state'])
            if args.mode=='once':
                return 1 if result['state'] in ('failed','worker_error') or delivery_state == 'worker_error' else 0
            # Polling is bounded even after persistent DB/adapter failures.
            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        return 0
    finally:
        engine.dispose()


if __name__=='__main__':
    limit_memory()
    raise SystemExit(main())
