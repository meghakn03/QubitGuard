import json
import logging
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from .models import CalibrationConfig
from .benchmark import run_calibration
from .reports import csv_report, html_report

logger=logging.getLogger('uvicorn.error.qubitguard')


def calibration_router(store,pool,slots):
    router=APIRouter(prefix='/api/calibration',tags=['calibration'])

    def execute(key,config):
        try:
            store.update(key,status='running')
            result=run_calibration(config,lambda done,total:store.update(key,progress=round(100*done/total)))
            store.update(key,status='completed',progress=100,result=result)
            logger.info('calibration_completed id=%s duration_s=%.3f hash=%s',key,result['provenance']['elapsed_seconds'],result['provenance']['data_sha256'])
        except Exception:
            logger.exception('calibration_failed id=%s',key)
            store.update(key,status='failed',error='Calibration failed. Check backend logs for details; try a smaller benchmark.')
        finally:
            slots.release()

    def get(key):
        item=store.get(key)
        if item is None: raise HTTPException(404,'Calibration benchmark not found')
        return item

    @router.post('/runs',status_code=202)
    def launch(config:CalibrationConfig):
        if not slots.acquire(blocking=False):
            raise HTTPException(429,'Local queue is full; wait for a simulation to finish')
        try:
            key=store.create(config.model_dump());pool.submit(execute,key,config)
        except Exception:
            slots.release();raise
        return {'id':key,'status':'queued'}

    @router.get('/runs')
    def history(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        return store.list(limit,offset)

    @router.get('/runs/{key}')
    def detail(key:str): return get(key)

    @router.get('/runs/{key}/export')
    def export(key:str,format:str=Query('json',pattern='^(json|csv|html)$')):
        item=get(key)
        if item['status']!='completed': raise HTTPException(409,'The report is available after completion')
        result=item['result']
        if format=='json': body=json.dumps(result,indent=2,allow_nan=False);mime='application/json'
        elif format=='csv': body=csv_report(result);mime='text/csv'
        else: body=html_report(result);mime='text/html'
        return Response(body,media_type=mime,headers={'Content-Disposition':f'attachment; filename="qubitguard-calibration-{key}.{format}"'})

    return router
