# Frota Pro | demo/gerar.py | Demonstração isolada com dados sintéticos.
# Gera exclusivamente dados fictícios; não acessa API nem banco operacional.
import csv,json,random
from datetime import date,timedelta
from pathlib import Path
from collections import defaultdict,deque
from decimal import Decimal as D
# A saída fica ao lado do script, isolada do Data Lake real.
R=Path(__file__).resolve().parent; OUT=R/'dados'; OUT.mkdir(exist_ok=True)
# Semente fixa permite reproduzir a mesma amostra e comparar testes.
r=random.Random(42); start=date(2025,1,1); end=date(2026,12,28)
# Cada modelo define unidade de consumo, referência estimada e quantidade por porte de unidade.
models={'CR':('CAT 773','h',45,3,4),'ES':('CAT 336','h',24,1,1),'CA':('CAT 950 GC','h',14,1,2),'RO':('Komatsu PC210','h',20,1,1),'PH':('SmartROC T40','h',20,0,1),'PN':('ROC 203','indireto',0,1,0),'CP':('Compressor 900 PCM','h',32,1,0),'CO':('Atego 1729','km',4,1,1)}
# Estruturas em memória guardam eventos, lotes FIFO, saldos e medidores acumulados.
fleet=[]; rows=defaultdict(list); lots=defaultdict(deque); balance=defaultdict(int); meter=defaultdict(float); pump=defaultdict(int); seq=0
# Distribui a frota fixa pelas cinco unidades conforme o porte.
for u in range(1,6):
 for k,(model,metric,ref,a,b) in models.items():
  for j in range(a if u<=2 else b): fleet.append(dict(id=f'{k}-{u}{j+1:02}',modelo=model,metrica=metric,referencia=ref,unidade=f'UN-{u:02}',tipo=k))
# Inclui os dois veículos compartilhados; a prancha é patrimônio sem motor próprio.
fleet += [dict(id='TR-001',modelo='CAT D6',metrica='h',referencia=22,unidade='CENTRAL',tipo='TR'),dict(id='PR-001',modelo='Volvo FH 540',metrica='km',referencia=1.5,unidade='CENTRAL',tipo='PR')]
assert len(fleet)==50
rows['equipamentos']=fleet
rows['patrimonio']=[dict(id='SR-001',modelo='Prancha 4 eixos',trator='PR-001',capacidade_pretendida_t=60)]
# Registra uma movimentação com identificador sequencial para rastreabilidade.
# Executa a responsabilidade de event. Entradas: day, kind, src, dst, qty, cost, ref.
def event(day,kind,src,dst,qty,cost,ref):
 global seq
 seq+=1; rows['movimentos'].append(dict(id=seq,data=str(day),tipo=kind,origem=src,destino=dst,litros=qty,valor=str(cost),referencia=ref))
# Entradas criam lotes valorizados; a referência é sintética, não uma NF real.
# Executa a responsabilidade de entry. Entradas: day, t, q, p, kind.
def entry(day,t,q,p,kind):
 ref=f'{kind}-{seq+1:06}'; lots[t].append([q,p,ref]);balance[t]+=q;event(day,kind,'',t,q,q*p,ref)
# Retira primeiro o lote mais antigo, preservando preço e identificação de origem.
# Executa a responsabilidade de take. Entradas: t, q.
def take(t,q):
 assert balance[t]>=q; balance[t]-=q; out=[]
 while q:
  a,p,n=lots[t][0]; x=min(a,q);out.append((x,p,n));q-=x;lots[t][0][0]-=x
  if not lots[t][0][0]:lots[t].popleft()
 return out
# Capacidade fisica dos tanques fixos e comboios.
capacidades = {
    'T1': 15000,
    'T2': 15000,
    'T3': 20000,
    'T4': 25000,
    'T5': 25000,
    **{f'C{u}': 2000 for u in range(1, 6)}
}

# Marco zero: 01/01/2025.
# Estoque inicial valorizado a R$ 6,00 por litro.
# Comboios iniciam vazios e recebem transferencias.
for u in range(1, 6):
    tanque = f'T{u}'
    saldo_inicial = capacidades[tanque] * 70 // 100
    entry(start, tanque, saldo_inicial, D('6.00'), 'ABERTURA')
    balance[f'C{u}'] = 0

# Estabelece o estoque inicial conhecido de cada tanque fixo e comboio.

import calendar

# Capacidade nominal de britagem por unidade (premissa sintetica).
BRITAGEM = {1:150, 2:200, 3:250, 4:320, 5:400}
METAS = BRITAGEM  # Chaves das unidades; nao representa meta mensal.
FATOR_PLANO = .90
# Calendario sintetico: feriados nacionais fixos e sexta-feira santa.
FERIADOS = {(1,1),(4,21),(5,1),(9,7),(10,12),(11,2),(11,15),(11,20),(12,25)}
SEXTA_SANTA = {date(2025,4,18), date(2026,4,3)}

def horas_plano(d, unidade):
 if d.weekday()==6 or (d.month,d.day) in FERIADOS or d in SEXTA_SANTA:
  return 0
 # Uma janela preventiva trimestral de quatro horas, escalonada por unidade.
 if d.month in (3,6,9,12) and d.day == 8+unidade:
  return 5
 return 9

CAMINHOES = {1: 3, 2: 3, 3: 4, 4: 4, 5: 4}

# Tempo de ciclo em minutos por unidade.
CICLOS = {1: 35, 2: 32, 3: 35, 4: 30, 5: 25}

CARGA_UTIL = 50
CAPACIDADE_ESCAVADEIRA = 400

# Premissas de perfuracao e movimentacao.
TON_POR_METRO = 30
METROS_HORA_PNEUMATICA = 12
METROS_HORA_HIDRAULICA = 20

# Gargalo nominal: britagem, transporte, escavacao e carregamento.
CAPACIDADE = {i:min(BRITAGEM[i], CAMINHOES[i]*CARGA_UTIL*60/CICLOS[i],
 CAPACIDADE_ESCAVADEIRA, 180*(1 if i<=2 else 2)/.60) for i in BRITAGEM}

# Persistent monthly demand and operational disruptions, independently seeded.
scenario = random.Random(2027)
profiles = {(y,m,u): scenario.uniform(.78,1.28) for y in (2025,2026) for m in range(1,13) for u in METAS}
events = {}
for y,m,u in profiles:
 for _ in range(scenario.randint(0,2)):
  first = date(y,m,scenario.randint(1,23))
  reason,duration,factor = scenario.choice([('QUEBRA_BRITADOR',4,.15),('CHUVA_INTENSA',3,.55),('FALTA_FRENTE',3,.30),('FRAGMENTACAO_RUIM',5,.70),('RESTRICAO_TRANSPORTE',4,.65)])
  for offset in range(duration):
   key = (first+timedelta(days=offset),u)
   if factor < events.get(key,('NORMAL',1))[1]: events[key]=(reason,factor)
last=1; allocation_start=start; day=start
while day<=end:
 # Percorre o calendário completo, inclusive dias sem produção.
 u=min(5,1+((day-start).days//150)%5); trip=u!=last
 if trip:
  # Mudança de unidade encerra a alocação anterior e registra transporte.
  rows['alocacoes'].append(dict(equipamento='TR-001',unidade=f'UN-{last:02}',inicio=str(allocation_start),fim=str(day-timedelta(days=1))))
  allocation_start=day; rows['mobilizacoes'].append(dict(data=str(day),equipamento='TR-001',veiculo='PR-001',origem=f'UN-{last:02}',destino=f'UN-{u:02}',km_carregado=120,km_vazio=120));last=u
 # Planejamento diario por unidade.
 demanda = {}
 capacidade_transporte = defaultdict(float)
 capacidade_carga = defaultdict(float)

 for i in METAS:
  nominal = CAPACIDADE[i] * horas_plano(day,i)
  meta_dia = nominal * FATOR_PLANO
  # Demanda pode superar a meta, mas nunca a capacidade nominal diaria.
  demanda[i] = min(nominal, meta_dia * profiles[day.year,day.month,i] * r.uniform(.88,1.15)) * events.get((day,i),('NORMAL',1))[1]

 for e in fleet:
  # Simula jornada líquida de nove horas e paradas corretivas.
  k = e['tipo']
  unit = u if k in ('TR','PR') else int(e['unidade'][-2:])
  planned = horas_plano(day,unit)
  work = planned > 0
  ton = demanda[unit]

  # Paradas simuladas, limitadas a jornada.
  stop = min(planned, round(r.uniform(.5, 3), 2)) if work and r.random() < .12 else 0
  available = max(0, planned - stop)

  # Horas requeridas por categoria de equipamento.
  produtividade_cr = CARGA_UTIL * 60 / CICLOS[unit]

  requeridas = {
   'CR': ton / (CAMINHOES[unit] * produtividade_cr),
   'ES': ton / CAPACIDADE_ESCAVADEIRA,
   'CA': ton * .60 / (180 * (1 if unit <= 2 else 2)),
   'PN': ton / TON_POR_METRO / METROS_HORA_PNEUMATICA,
   'PH': ton / TON_POR_METRO / METROS_HORA_HIDRAULICA,
   'CP': ton / TON_POR_METRO / METROS_HORA_PNEUMATICA,
   'RO': ton * .04 / 50,
   'CO': 2 + ton / 1500 if work else 0,
   'TR': ton / 800,
   'PR': 0
  }

  hours = round(min(available, requeridas[k]), 2)

  # Mobilizacao: equipamento transportado nao opera.
  if k == 'PR':
   hours = 5 if trip else 0
   planned = 9 if trip else 0
   stop = 0

  if k == 'TR' and trip:
   hours = 0
   stop = 0
   planned = 0

  km = 240 if k == 'PR' and trip else (
   round(hours * 12, 2) if k == 'CO' else 0
  )

  # Capacidade produtiva efetivamente disponibilizada.
  if k == 'CR':
   capacidade_transporte[unit] += hours * produtividade_cr

  if k == 'ES':
   capacidade_carga[unit] += hours * CAPACIDADE_ESCAVADEIRA

  ref=e['referencia']; expected=128 if k=='PR' and trip else km/ref if e['metrica']=='km' else hours*ref
  if k=='PN':expected=0
  # A perfuração pneumática não consome diesel diretamente; o compressor acompanha suas horas.
  if k=='CP':
   pn=next(x for x in reversed(rows['operacao']) if x['data']==str(day) and x['unidade']==f'UN-{unit:02}' and x['equipamento'].startswith('PN-')); hours=pn['horas'];stop=pn['corretiva'];expected=hours*ref
  q=round(expected*r.uniform(.85,1.18)); t=f'T{unit}'; c=f'C{unit}'; cost=D(0)
  # Reabastece estoque e comboio antes de registrar consumo, sem duplicar transferências.
  if q:
   # Calcula quanto sera necessario transferir.
   necessidade = 2000 - balance[c] if balance[c] < q else 0

   # Repoe o tanque fixo quando o saldo for insuficiente
   # para a transferencia ou estiver abaixo da reserva.
   if balance[t] < necessidade + 3000:
    quantidade = capacidades[t] - balance[t]
    if quantidade > 0:
     preco = D(str(round(r.uniform(5.6, 6.6), 2)))
     entry(day, t, quantidade, preco, 'COMPRA')

   # Impede compras acima da capacidade fisica.
   assert balance[t] <= capacidades[t]

   if balance[c]<q:
    refill=2000-balance[c]
    parts=take(t,refill);lots[c].extend([list(x) for x in parts]);balance[c]+=refill;event(day,'TRANSFERENCIA',t,c,refill,sum(x*p for x,p,n in parts),'LOTE_PRESERVADO')
   # Apropria o custo dos lotes efetivamente retirados ao equipamento.
   parts=take(c,q);cost=sum(x*p for x,p,n in parts);event(day,'CONSUMO',c,e['id'],q,cost,'ABASTECIMENTO'); pump[c]+=q
   for x,p,n in parts:rows['peps_lotes'].append(dict(movimento=seq,nota=n,litros=x,preco=str(p)))
  # Acumula medidor e registra o evento diário, mesmo sem consumo.
  before=meter[e['id']];meter[e['id']]+=km if e['metrica']=='km' else hours
  rows['operacao'].append(dict(data=str(day),equipamento=e['id'],unidade=f'UN-{unit:02}',programadas=planned,horas=hours,corretiva=stop,ociosas=round(max(0,planned-hours-stop),2),km=km,medidor_inicio=round(before,2),medidor_fim=round(meter[e['id']],2),litros=q,referencia_litros=round(expected,2),custo=str(cost),encerrante=pump[c],motivo='CORRETIVA_SIMULADA' if stop else events.get((day,unit),('SEM_CORRETIVA',1))[0] if work else 'SEM_CORRETIVA'))
 # Meta baseada no calendário e na capacidade nominal; produção limitada pela frota.
 # Producao limitada pelo gargalo operacional.
 for i in METAS:
  meta = CAPACIDADE[i] * horas_plano(day,i) * FATOR_PLANO

  toneladas = min(
   demanda[i],
   capacidade_transporte[i],
   capacidade_carga[i]
  )

  assert toneladas <= CAPACIDADE[i]*horas_plano(day,i)+.01
  rows['producao'].append(dict(
   data=str(day),
   unidade=f'UN-{i:02}',
   meta=round(meta, 2),
   toneladas=round(toneladas, 2)
  ))
 # Registra posição física e financeira diária de cada tanque.
 for t,q in balance.items():rows['estoque'].append(dict(data=str(day),tanque=t,litros=q,valor=str(sum(a*p for a,p,n in lots[t]))))
 day+=timedelta(days=1)
rows['alocacoes'].append(dict(equipamento='TR-001',unidade=f'UN-{last:02}',inicio=str(allocation_start),fim=str(end)))

# ---------------------------------------------------------------------------
# ETAPA 2 — MODELO DE CONSUMO COM COMPORTAMENTO OPERACIONAL
# ---------------------------------------------------------------------------
# A etapa anterior reproduz exatamente o planejamento, a produção, as jornadas,
# os deslocamentos e os medidores homologados na demonstração. O consumo antigo
# é descartado. Esta segunda etapa recalcula todos os eventos de combustível a
# partir dos mesmos apontamentos, sem ajustar artificialmente os gráficos.
# Cada premissa abaixo é fictícia, não uma medição ou especificação de fabricante.
# Fatores negativos indicam ganho de eficiência frente à referência por hora/km.
PERFIL_UNIDADE = {1: -.060, 2: .045, 3: .010, 4: -.020, 5: .075}

# Cenários persistentes: (unidade, início, fim, categoria, equipamento, efeito, causa).
# As datas são inclusivas. Uma categoria ou equipamento vazio abrange todos.
CENARIOS_CONSUMO = [
    (1,'2025-07-01','2025-12-31','CR','',-.055,'Melhoria simulada das vias de transporte'),
    (1,'2026-08-01','2026-10-31','CR','', .065,'Aumento simulado da resistência ao rolamento'),
    (2,'2025-03-01','2025-08-31','CR','', .190,'Pistas degradadas e maior resistência ao rolamento'),
    (2,'2025-10-01','2026-06-30','CR','',-.075,'Recuperação simulada das vias e do ritmo'),
    (2,'2026-11-01','2026-12-28','CR','', .075,'Retorno simulado de restrições de transporte'),
    (3,'2025-08-01','2026-01-31','','CR-301', .260,'Perda simulada de eficiência do caminhão'),
    (3,'2026-02-01','2026-06-30','','CR-301',-.025,'Eficiência recuperada após intervenção simulada'),
    (3,'2026-03-01','2026-05-31','','ES-301', .190,'Escavação com resistência maior que a referência'),
    (4,'2025-02-01','2025-05-31','ES','', .100,'Material com maior resistência à escavação'),
    (4,'2026-01-01','2026-04-30','CR','', .125,'Condições simuladas de transporte desfavoráveis'),
    (4,'2026-01-01','2026-04-30','ES','', .170,'Fragmentação e resistência da rocha desfavoráveis'),
    (4,'2026-07-01','2026-10-31','CR','',-.060,'Melhoria simulada na gestão de transporte'),
    (5,'2025-01-01','2025-04-30','CR','', .120,'Condições simuladas de transporte crítico'),
    (5,'2026-02-01','2026-04-30','CR','', .180,'Desgaste e condições de pista desfavoráveis'),
    (5,'2026-05-01','2026-08-31','CR','',-.145,'Recuperação simulada após revisão e melhoria das vias'),
    (5,'2026-09-01','2026-12-28','CR','', .150,'Novo período simulado de perda de eficiência'),
    (5,'2026-09-01','2026-12-28','ES','', .145,'Escavação em condição de maior esforço'),
]
# Efeito adicional em dias de ocorrências operacionais existentes (por tipo).
# Não se atribui consumo ao equipamento que não trabalhou.
EFEITO_OCORRENCIA = {
    'CHUVA_INTENSA': {'CR': .055, 'CA': .035, 'CO': .035},
    'FRAGMENTACAO_RUIM': {'ES': .080, 'RO': .100, 'PH': .045, 'CP': .040},
    'RESTRICAO_TRANSPORTE': {'CR': .050, 'CO': .025},
}

def recalcular_combustivel():
    """Reconstruir o livro de combustível completo com rastreabilidade PEPS."""
    global seq
    rng = random.Random(94117)       # Semente isolada do planejamento.
    rng_preco = random.Random(88731) # Preço não interfere na produtividade.
    cadastro = {e['id']: e for e in fleet}
    # Tendência persistente por equipamento e flutuação mensal por unidade.
    desvio_equip = {e['id']: rng.uniform(-.045, .045) for e in fleet}
    desvio_mes = {(y, m, i): rng.uniform(-.040, .040)
                  for y in (2025, 2026) for m in range(1, 13) for i in range(1, 6)}

    # Apagar APENAS as estruturas em memória geradas da primeira simulação.
    # Não apagar arquivos, API, dados privados nem qualquer coisa fora do demo.
    for chave in ('movimentos', 'peps_lotes', 'estoque'):
        rows[chave] = []
    lots.clear()
    balance.clear()
    pump.clear()
    seq = 0

    # Abertura valorizada com os mesmos saldos de 01/01/2025 e capacidades.
    for i in range(1, 6):
        t = f'T{i}'
        entry(start, t, capacidades[t] * 70 // 100, D('6.00'), 'ABERTURA')
        balance[f'C{i}'] = 0

    trilha = []
    datas = {}
    for op in rows['operacao']:
        datas.setdefault(op['data'], []).append(op)
    for data, operacoes in datas.items():
        dia = date.fromisoformat(data)
        for op in operacoes:
            equipamento = cadastro[op['equipamento']]
            k = equipamento['tipo']
            unit = int(op['unidade'][-2:])
            t, c = f'T{unit}', f'C{unit}'
            # Referência baseada nas horas ou km EFETIVAMENTE medidos.
            # A pneumática é movida pelo compressor: não duplicar o diesel.
            ref = D(str(equipamento['referencia']))
            if equipamento['metrica'] == 'indireto':
                esperado = D(0)
            elif equipamento['metrica'] == 'km':
                esperado = D(str(op['km'])) / ref
            else:
                esperado = D(str(op['horas'])) * ref
            esperado = esperado.quantize(D('.01'))
            # Isso também corrige a antiga referência especial da prancha:
            # 240 km / 1,5 km/L = 160 L (não 128 L).
            op['referencia_litros'] = float(esperado)
            efeito_unidade = PERFIL_UNIDADE[unit]
            efeito_equipamento = desvio_equip[equipamento['id']]
            efeito_mes = desvio_mes[dia.year, dia.month, unit]
            efeito_janela = 0.0
            causas = []
            for un, inicio, fim, tipo, eid, efeito, causa in CENARIOS_CONSUMO:
                if (un == unit and inicio <= data <= fim
                    and (not tipo or tipo == k)
                    and (not eid or eid == equipamento['id'])):
                    efeito_janela += efeito
                    causas.append(causa)
            efeito_evento = EFEITO_OCORRENCIA.get(op['motivo'], {}).get(k, 0.0)
            if efeito_evento:
                causas.append(op['motivo'])
            # Ruído diário sem viés positivo artificial. Os efeitos persistentes
            # não se anulam quando a série é agrupada por mês ou equipamento.
            ruido = rng.triangular(-.085, .085, 0)
            fator = max(.72, min(1.48, 1 + efeito_unidade + efeito_equipamento
                                + efeito_mes + efeito_janela + efeito_evento + ruido))
            qtd = round(esperado * D(str(fator))) if esperado else 0
            custo = D(0)
            if qtd:
                assert qtd <= capacidades[c], 'Abastecimento não cabe no comboio'
                necessidade = capacidades[c] - balance[c] if balance[c] < qtd else 0
                if balance[t] < necessidade + 3000:
                    compra = capacidades[t] - balance[t]
                    if compra > 0:
                        preco = D(str(round(rng_preco.uniform(5.6, 6.6), 2)))
                        entry(dia, t, compra, preco, 'COMPRA')
                assert 0 <= balance[t] <= capacidades[t]
                if necessidade:
                    parcelas = take(t, necessidade)
                    lots[c].extend([list(x) for x in parcelas])
                    balance[c] += necessidade
                    event(dia, 'TRANSFERENCIA', t, c, necessidade,
                          sum(x*p for x,p,n in parcelas), 'LOTE_PRESERVADO')
                assert 0 <= balance[c] <= capacidades[c]
                parcelas = take(c, qtd)
                custo = sum(x*p for x,p,n in parcelas)
                event(dia, 'CONSUMO', c, equipamento['id'], qtd, custo, 'ABASTECIMENTO')
                pump[c] += qtd
                for x,p,n in parcelas:
                    rows['peps_lotes'].append(dict(movimento=seq, nota=n, litros=x, preco=str(p)))
            op.update(litros=qtd, custo=str(custo), encerrante=pump[c])
            # Trilha das premissas, separada do DW já existente.
            if esperado:
                trilha.append(dict(data=data, unidade=op['unidade'], equipamento=equipamento['id'],
                    referencia_litros=str(esperado), consumo_litros=qtd,
                    efeito_unidade_pct=round(100*efeito_unidade, 3),
                    efeito_equipamento_pct=round(100*efeito_equipamento, 3),
                    efeito_mes_pct=round(100*efeito_mes, 3),
                    efeito_cenario_pct=round(100*efeito_janela, 3),
                    efeito_ocorrencia_pct=round(100*efeito_evento, 3),
                    ruido_pct=round(100*ruido, 3), fator_final=round(fator, 6),
                    causa='; '.join(causas) if causas else 'Perfil operacional sintético'))

        # Posição física e valorizada de cada tanque, no fechamento diário.
        for tanque, volume in balance.items():
            rows['estoque'].append(dict(data=data, tanque=tanque, litros=volume,
                valor=str(sum(a*p for a,p,n in lots[tanque]))))
    # Os arquivos de premissas ficam fora da pasta dados/ para não alterar
    # a interface do carregador PostgreSQL atual.
    with (R/'cenarios_consumo.csv').open('w', newline='', encoding='utf8') as f:
        w = csv.writer(f)
        w.writerow(['unidade','inicio','fim','categoria','equipamento','efeito_fracao','premissa'])
        w.writerows(CENARIOS_CONSUMO)
    with (R/'auditoria_consumo.csv').open('w', newline='', encoding='utf8') as f:
        w = csv.DictWriter(f, fieldnames=list(trilha[0]))
        w.writeheader()
        w.writerows(trilha)

recalcular_combustivel()
# ---------------------------------------------------------------------------
# A partir daqui são validados e exportados APENAS os dados recalculados.
# ---------------------------------------------------------------------------

# Confere conservação de volume, capacidade e correspondência com operação.
opening=sum(x['litros'] for x in rows['movimentos'] if x['tipo']=='ABERTURA'); purchases=sum(x['litros'] for x in rows['movimentos'] if x['tipo']=='COMPRA'); consumption=sum(x['litros'] for x in rows['movimentos'] if x['tipo']=='CONSUMO'); assert opening+purchases-consumption==sum(balance.values()); assert all(0<=x['litros']<=capacidades[x['tanque']] for x in rows['estoque']); assert sum(x['litros'] for x in rows['operacao'])==consumption
# Usa Decimal para evitar arredondamento binário nos valores monetários.
money=lambda kinds:sum(D(x['valor']) for x in rows['movimentos'] if x['tipo'] in kinds)
assert money(('ABERTURA','COMPRA'))-money(('CONSUMO',))==sum(a*p for queue in lots.values() for a,p,n in queue)
# Exporta planejamento auditavel fora da pasta de carga existente.
with (R/'planejamento_producao.csv').open('w',newline='',encoding='utf8') as f:
 w=csv.writer(f); w.writerow(['data','unidade','capacidade_th','horas_planejadas','fator','meta_toneladas'])
 d=start
 while d<=end:
  for i in METAS:
   h=horas_plano(d,i); w.writerow([d,f'UN-{i:02}',CAPACIDADE[i],h,FATOR_PLANO,round(CAPACIDADE[i]*h*FATOR_PLANO,2)])
  d+=timedelta(days=1)
# Exporta tabelas CSV independentes e um resumo de aceite.
for name,data in rows.items():
 with (OUT/(name+'.csv')).open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=data[0]);w.writeheader();w.writerows(data)
summary=dict(equipamentos=len(fleet),abertura=opening,compras=purchases,consumo=consumption,saldo=sum(balance.values()),custo=str(money(('CONSUMO',))),registros={k:len(v) for k,v in rows.items()});(OUT/'aceite.json').write_text(json.dumps(summary,indent=2));print(summary)
