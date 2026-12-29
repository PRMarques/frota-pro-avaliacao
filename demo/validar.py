# Frota Pro | demo/validar.py | Demonstração isolada com dados sintéticos.
# Validação independente dos CSV gerados, sem acesso ao ambiente real.
import csv,json
from pathlib import Path
from decimal import Decimal as D
from collections import defaultdict
# Lê as tabelas de entrada como texto; conversões explícitas ocorrem nas verificações.
p=Path(__file__).parent/'dados'
# Lê dados: read. Entradas: n.
def read(n):return list(csv.DictReader((p/(n+'.csv')).open(encoding='utf8')))
# Acumula custo dos lotes por movimento para confrontar o valor contabilizado.
e=read('equipamentos'); o=read('operacao'); m=read('movimentos'); s=read('estoque'); l=read('peps_lotes'); assert len(e)==50 and len({x['id'] for x in e})==50
prev={}; bal=defaultdict(int); val=defaultdict(D); costs=defaultdict(D)
# Confere continuidade dos medidores, jornada e consumo não negativo.
for x in l:costs[x['movimento']]+=D(x['litros'])*D(x['preco'])
for x in o:
 # Reconstitui o estoque evento a evento, incluindo as duas pernas da transferência.
 k=x['equipamento']; a,b=map(D,(x['medidor_inicio'],x['medidor_fim'])); assert b>=a and (k not in prev or prev[k]==a);prev[k]=b;assert D(x['horas'])<=9;assert D(x['litros'])>=0
for x in m:
 q=int(x['litros']); v=D(x['valor']); a,b=x['origem'],x['destino'];t=x['tipo']
 if t in ('ABERTURA','COMPRA','TRANSFERENCIA'):bal[b]+=q;val[b]+=v
 # Verifica custo PEPS e capacidade a cada movimentação.
 if t in ('TRANSFERENCIA','CONSUMO'):bal[a]-=q;val[a]-=v;assert bal[a]>=0 and val[a]>=0
 if t=='CONSUMO':assert costs[x['id']]==v
 # Compara o saldo reconstituído com a última posição diária.
 for k in bal:assert bal[k]<=(30000 if k.startswith('T') else 2000)
for x in s:
 if x['data']==s[-1]['data']:assert bal[x['tanque']]==int(x['litros']) and val[x['tanque']]==D(x['valor'])
print('OK: 50 equipamentos, continuidade dos medidores, jornada, capacidade de estoques a cada movimento, PEPS e saldos finais.')
