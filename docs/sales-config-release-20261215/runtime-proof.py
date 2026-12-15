"""Pure rule evaluation in the deployed process image; no DB reads or writes."""
import json
from app.models.schemas import RawDataRecord
from app.services.data_cleaner import _matches_intervention_rule
from app.services.sales_condition import validate_sales_condition
checks=[]
for condition,expected in [({'op':'eq','value':0},{0}),({'op':'lt','value':1},{0}),({'op':'lte','value':1},{0,1}),({'op':'gt','value':1},{2,2147483647}),({'op':'gte','value':1},{1,2,2147483647}),({'op':'between','min':0,'max':1},{0,1})]:
    for qty in [None,0,1,2,2147483647]:
        result=_matches_intervention_rule(RawDataRecord(sales_qty=qty),{'name':'只读运行镜像核验','conditions':{'sales_qty':condition}})
        assert result==(qty in expected),(qty,condition)
        checks.append({'quantity':qty,'condition':condition,'matched':result})
for invalid in [True,-1,0.5,2147483648,None]:
    try:validate_sales_condition({'op':'eq','value':invalid})
    except ValueError:pass
    else:raise AssertionError('invalid threshold accepted')
print(json.dumps({'passed':len(checks)+5,'checks':checks,'databaseReads':0,'databaseWrites':0},ensure_ascii=False))
