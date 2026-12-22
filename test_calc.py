import pandas as pd
from charts.calc import apply_calc_fields as f
df = pd.DataFrame({'rev':[10,20,None],'cost':[4,0,1],'city':['Pune','Nashik',None],'d':['2026-01-05','2026-02-10',None]})
C=lambda c:{'col':c}; N=lambda n:{'num':n}
def run(op,*a,**k): return f(df,[{'name':'x','op':op,'args':list(a),**k}])['x'].tolist()
assert run('sub',C('rev'),C('cost'))[:2]==[6,20]
assert pd.isna(run('div',C('rev'),C('cost'))[1])
assert run('if',C('rev'),N(15),{'text':'hi'},{'text':'lo'},cmp='gt')==['lo','hi','lo']
assert run('if',C('city'),{'text':'Pune'},N(1),N(0),cmp='eq')==[1,0,0]
for op in ('upper','lower','length'): run(op,C('city'))
assert run('left',C('city'),N(2))[:2]==['Pu','Na']
run('concat',C('city'),C('city'))
assert run('year',C('d'))[0]==2026 and run('weekday',C('d'))[0]=='Monday'
assert run('round',{'op':'div','args':[C('rev'),N(3)]},N(1))[0]==3.3
for bad in [('add',C('city'),N(1)),('year',C('rev')),('eval',C('rev')),('abs',C('nope'))]:
    try: run(*bad); raise SystemExit('no error: %s'%bad[0])
    except ValueError as e: print(bad[0],'->',e)
assert list(df.columns)==['rev','cost','city','d']
print('OK')