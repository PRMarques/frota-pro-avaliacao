# -*- coding: utf-8 -*-
"""Frota Pró | planejamento de reposição por unidade, exclusivamente demo.

Compara o estoque/movimentos já conciliados com uma política simulada de
pedidos. Prazo: 2 dias de calendário. Ponto nominal: 3.000 L, ou 4.000 L
na UN-05. Antecipação por risco: previsão baseada nos últimos 28 dias.
Nunca altera abastecimentos, produção, PEPS, saldos ou pedidos reais.
Uso: python demo/melhorar_estoque.py
Teste: python demo/melhorar_estoque.py --test --dados demo/dados
"""
import argparse
import csv
import io
import json
import math
import subprocess
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from decimal import Decimal

PG="frota_pro_demo_validado"
BI="frota_pro_demo_bi"
BANCO="Frota Pro Demo"
VIEW="vw_reposicao_demo"
START=date(2025,1,1)
END=date(2026,12,28)
CAP={1:15000,2:15000,3:20000,4:25000,5:25000}
LOTE={1:10000,2:10000,3:15000,4:20000,5:20000}
# Valores iniciais de previsão (premissas), substituídos gradualmente por
# consumos observados anteriores. Não utiliza consumo futuro para decidir.
SEMENTE={1:800,2:1000,3:1300,4:1500,5:1700}
COLS=["data","unidade","saldo_base","saldo_planejado","saldo_tanque_base",
      "saldo_tanque_planejado","saldo_comboio_planejado","capacidade_tanque",
      "consumo","compras_base","recebimentos_planejados","ponto_pedido",
      "ponto_preventivo","pedidos_emitidos","quantidade_pedida",
      "alerta_base","unidade_alerta","volume_sugerido"]
PCOLS=["id","unidade","data_pedido","data_prevista","data_recebimento",
       "litros","saldo_no_pedido","ponto_pedido","ponto_preventivo","motivo","status"]
METRICAS={
    "estoque_medio_base":("SUM(saldo_base)::numeric / NULLIF(COUNT(DISTINCT data),0)","Estoque médio atual"),
    "estoque_medio_planejado":("SUM(saldo_planejado)::numeric / NULLIF(COUNT(DISTINCT data),0)","Estoque médio planejado"),
    "compras_mes":("SUM(compras_base)","Comprado (atual)"),
    "recebimentos_mes":("SUM(recebimentos_planejados)","Recebimento planejado"),
    "consumo_mes":("SUM(consumo)","Abastecimentos"),
    "saldo_atual_unidade":("SUM(saldo_base)","Saldo disponível"),
    "ponto_unidade":("SUM(ponto_pedido)","Ponto de pedido"),
    "lote_sugerido_unidade":("SUM(volume_sugerido)","Pedido sugerido"),
}

def exigir(ok,msg):
    if not ok:raise RuntimeError(msg)

def ler(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def gravar(p,cols,rows):
    with p.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)

def simular(p):
    op=defaultdict(list);est={};compras=defaultdict(int)
    for x in ler(p/"operacao.csv"):
        op[(x["unidade"],date.fromisoformat(x["data"]))].append(int(x["litros"]))
    for x in ler(p/"estoque.csv"):
        est[(x["tanque"],date.fromisoformat(x["data"]))]=int(x["litros"])
    for x in ler(p/"movimentos.csv"):
        if x["tipo"]=="COMPRA":
            compras[(int(x["destino"][1:]),date.fromisoformat(x["data"]))]+=int(x["litros"])
    exigir(sum(sum(v) for v in op.values())==3971987 and sum(compras.values())==3982375,
           "Base diferente da versão conciliada.")
    dias=(END-START).days+1
    exigir(len(est)==dias*10 and len(op)==dias*5,"Histórico incompleto.")
    rows=[];pedidos=[]
    for i,cap in CAP.items():
        u=f"UN-{i:02}"
        tanque=cap*7//10;combo=0
        nominal=4000 if i==5 else 3000
        hist=deque([SEMENTE[i]]*28,maxlen=28)
        pendente=None;dia=START
        while dia<=END:
            receb=0;n_ped=0;vol_ped=0
            if pendente and dia==date.fromisoformat(pendente["data_prevista"]):
                receb=pendente["litros"]
                tanque+=receb
                exigir(tanque<=cap,f"Recebimento acima da capacidade de {u}.")
                pendente["data_recebimento"]=str(dia);pendente["status"]="RECEBIDO"
                pendente=None
            media=sum(hist)/len(hist)
            pico=max(a+b for a,b in zip(hist,list(hist)[1:]))
            # O aviso preventivo não altera o ponto nominal informado pelo usuário.
            preventivo=math.ceil(max(nominal,2*media+1000,pico+1000)/500)*500
            def emitir():
                nonlocal pendente,n_ped,vol_ped
                saldo=tanque+combo
                if pendente is None and saldo<=preventivo:
                    # Lote típico por unidade, limitado ao espaço do tanque fixo.
                    # Comboio é estoque operacional, não capacidade de recebimento.
                    q=min(LOTE[i],((cap-tanque)//500)*500)
                    if q>0:
                        pendente={"id":len(pedidos)+1,"unidade":u,"data_pedido":str(dia),
                                  "data_prevista":str(dia+timedelta(days=2)),
                                  "data_recebimento":"","litros":q,"saldo_no_pedido":saldo,
                                  "ponto_pedido":nominal,"ponto_preventivo":preventivo,
                                  "motivo":"PONTO_PEDIDO" if saldo<=nominal else "ANTECIPACAO_RISCO",
                                  "status":"EM_TRANSITO"}
                        pedidos.append(pendente);n_ped+=1;vol_ped+=q
            emitir()
            total=0
            for q in op[(u,dia)]:
                if q==0:continue
                if combo<q:
                    transf=min(2000-combo,tanque)
                    tanque-=transf;combo+=transf
                exigir(combo>=q,f"Ruptura simulada em {u}, {dia}. Política não aprovada.")
                combo-=q;total+=q;emitir()
            exigir(0<=tanque<=cap and 0<=combo<=2000,"Capacidade ou saldo inválido.")
            tb=est[(f"T{i}",dia)]
            sb=tb+est[(f"C{i}",dia)]
            # Na origem há recebimentos, não pedidos em trânsito. O alerta
            # histórico é recomendação; não afirma que um pedido real foi emitido.
            alerta="EMITIR PEDIDO" if sb<=nominal else "ANTECIPAR" if sb<=preventivo else "OK"
            sugestao=min(LOTE[i],((cap-tb)//500)*500) if alerta!="OK" else 0
            rows.append(dict(zip(COLS,[str(dia),u,sb,tanque+combo,tb,tanque,combo,cap,
                         total,compras[(i,dia)],receb,nominal,preventivo,n_ped,vol_ped,
                         alerta,u+" | "+alerta,sugestao])))
            hist.append(total);dia+=timedelta(days=1)
    rows.sort(key=lambda x:(x["data"],x["unidade"]))
    exigir(len(rows)==dias*5,"Quantidade de posições divergente.")
    # Conservação de volume por unidade no cenário: abertura + recebimentos
    # - consumo = saldo final. Pedidos em trânsito não entram no estoque.
    for i,cap in CAP.items():
        u=f"UN-{i:02}";a=[x for x in rows if x["unidade"]==u]
        exigir(cap*7//10+sum(x["recebimentos_planejados"] for x in a)
               -sum(x["consumo"] for x in a)==a[-1]["saldo_planejado"],
               "Conservação de volume falhou.")
        exigir(all(x["saldo_planejado"]>=0 for x in a),"Saldo negativo.")
    real=sum(x["saldo_base"] for x in rows)/dias
    sim=sum(x["saldo_planejado"] for x in rows)/dias
    info={"dias":dias,"unidades":5,"estoque_medio_base":round(real,2),
          "estoque_medio_planejado":round(sim,2),"reducao_pct":round(100*(real-sim)/real,2),
          "pedidos_simulados":len(pedidos),"antecipacoes":sum(x["motivo"]=="ANTECIPACAO_RISCO" for x in pedidos),
          "recebidos":sum(x["status"]=="RECEBIDO" for x in pedidos),"rupturas_simuladas":0,
          "prazo_dias":2,"ponto_nominal_litros":{"UN-01":3000,"UN-02":3000,"UN-03":3000,"UN-04":3000,"UN-05":4000},
          "lotes_pretendidos_litros":{f"UN-{i:02}":v for i,v in LOTE.items()}}
    for x in rows[-5:]:
        print(x["unidade"],"saldo atual",x["saldo_base"],"ponto",x["ponto_pedido"],
              "alerta",x["alerta_base"],"sugestão",x["volume_sugerido"])
    print(json.dumps(info,ensure_ascii=False,indent=2))
    return rows,pedidos,info

DDL="""
BEGIN;
DO $$ BEGIN
 IF current_database()<>'frota_demo' OR current_user<>'demo' THEN
 RAISE EXCEPTION 'Banco demo nao confirmado'; END IF;
END $$;
CREATE TABLE IF NOT EXISTS dw.fato_reposicao_demo (
 data date NOT NULL, unidade text NOT NULL,
 saldo_base integer NOT NULL, saldo_planejado integer NOT NULL,
 saldo_tanque_base integer NOT NULL,saldo_tanque_planejado integer NOT NULL,
 saldo_comboio_planejado integer NOT NULL,capacidade_tanque integer NOT NULL,
 consumo integer NOT NULL,compras_base integer NOT NULL,recebimentos_planejados integer NOT NULL,
 ponto_pedido integer NOT NULL,ponto_preventivo integer NOT NULL,
 pedidos_emitidos integer NOT NULL,quantidade_pedida integer NOT NULL,
 alerta_base text NOT NULL,unidade_alerta text NOT NULL,volume_sugerido integer NOT NULL,
 PRIMARY KEY(data,unidade),
 CHECK(saldo_tanque_planejado BETWEEN 0 AND capacidade_tanque),
 CHECK(saldo_comboio_planejado BETWEEN 0 AND 2000),
 CHECK(saldo_planejado=saldo_tanque_planejado+saldo_comboio_planejado),
 CHECK(ponto_preventivo>=ponto_pedido), CHECK(volume_sugerido>=0)
);
CREATE TABLE IF NOT EXISTS dw.fato_pedido_demo (
 id integer PRIMARY KEY,unidade text NOT NULL,data_pedido date NOT NULL,
 data_prevista date NOT NULL,data_recebimento date,litros integer NOT NULL,
 saldo_no_pedido integer NOT NULL,ponto_pedido integer NOT NULL,
 ponto_preventivo integer NOT NULL,motivo text NOT NULL,status text NOT NULL,
 CHECK(data_prevista=data_pedido+2),CHECK(litros>0),
 CHECK(data_recebimento IS NULL OR data_recebimento=data_prevista)
);
TRUNCATE dw.fato_reposicao_demo,dw.fato_pedido_demo;
"""
VALIDAR_SQL="""
CREATE OR REPLACE VIEW analytics.vw_reposicao_demo AS SELECT * FROM dw.fato_reposicao_demo;
DO $$ BEGIN
 IF (SELECT count(*) FROM dw.fato_reposicao_demo)<>3635 THEN
 RAISE EXCEPTION 'Contagem de posicoes incorreta'; END IF;
 IF EXISTS(
 SELECT data,unidade,saldo_base,consumo,compras_base FROM dw.fato_reposicao_demo
 EXCEPT
 SELECT e.data,e.unidade,e.saldo, o.consumo,COALESCE(m.compras,0)
 FROM (SELECT data::date data,'UN-0'||substring(tanque from 2) unidade,
              sum(litros::integer) saldo FROM gold.estoque GROUP BY 1,2) e
 JOIN (SELECT data::date data,unidade,sum(litros::integer) consumo FROM gold.operacao GROUP BY 1,2) o
 ON o.data=e.data AND o.unidade=e.unidade
 LEFT JOIN (SELECT data::date data,'UN-0'||substring(destino from 2) unidade,
              sum(litros::integer) compras FROM gold.movimentos WHERE tipo='COMPRA' GROUP BY 1,2) m
 ON m.data=e.data AND m.unidade=e.unidade) THEN
 RAISE EXCEPTION 'O cenario diverge da base aprovada'; END IF;
 IF (SELECT sum(consumo) FROM dw.fato_reposicao_demo)<>3971987 THEN
 RAISE EXCEPTION 'Consumo divergente'; END IF;
 IF EXISTS (SELECT unidade FROM dw.fato_reposicao_demo GROUP BY unidade
            HAVING SUM(recebimentos_planejados)-SUM(consumo)
            +MAX(capacidade_tanque)*7/10 <>
            MAX(saldo_planejado) FILTER(WHERE data='2026-12-28')) THEN
 RAISE EXCEPTION 'Conciliacao planejada falhou'; END IF;
END $$;
COMMIT;
"""

def copy_sql(table,cols,rows):
    out=io.StringIO(newline="")
    w=csv.DictWriter(out,fieldnames=cols,lineterminator="\n");w.writeheader();w.writerows(rows)
    return f"COPY {table} ({','.join(cols)}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE);\n"+out.getvalue()+"\\.\n"

def carregar(rows,pedidos):
    # Somente as duas novas fatos e a view são criadas/recarregadas.
    info=json.loads(subprocess.check_output(["docker","inspect",PG],text=True))[0]
    env=dict(x.split("=",1) for x in info["Config"]["Env"] if "=" in x)
    exigir(info["State"]["Running"] and env.get("POSTGRES_DB")=="frota_demo"
          and env.get("POSTGRES_USER")=="demo","Container demo não confirmado.")
    sql=DDL+copy_sql("dw.fato_reposicao_demo",COLS,rows)+copy_sql("dw.fato_pedido_demo",PCOLS,pedidos)+VALIDAR_SQL
    subprocess.run(["docker","exec","-i",PG,"psql","-U","demo","-d","frota_demo",
                    "-v","ON_ERROR_STOP=1"],input=sql.encode("utf-8"),check=True)
    print("BANCO: cenário isolado e base original conferida.")

def configurar_bi():
    from superset.app import create_app
    app=create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.connectors.sqla.models import SqlaTable,SqlMetric
        banco=db.session.query(Database).filter_by(database_name=BANCO).one()
        panel=db.session.query(Dashboard).filter_by(slug="frota-pro-estoque").one()
        central=db.session.query(Dashboard).filter_by(slug="frota-pro-central").one()
        stores=[db.session.query(SqlaTable).filter_by(database_id=banco.id,
                  schema="analytics",table_name=x).one() for x in ("vw_estoque","vw_movimentacoes")]
        ds=db.session.query(SqlaTable).filter_by(database_id=banco.id,schema="analytics",table_name=VIEW).one_or_none()
        allowed={x.id for x in stores}
        if ds:allowed.add(ds.id)
        novos=[
          (("Estoque | fechamento diário (L)","Estoque médio mensal | atual × política (L)"),
            "Estoque médio mensal | atual × política (L)","echarts_timeseries_smooth",
            ["estoque_medio_base","estoque_medio_planejado"],"data",False),
          (("Compras e consumo por dia (L) | grupo","Compras e consumo por dia (L)",
            "Compras e abastecimentos | comparação mensal (L)"),
            "Compras e abastecimentos | comparação mensal (L)","echarts_timeseries_bar",
            ["compras_mes","recebimentos_mes","consumo_mes"],"data",False),
          (("Ocupação por tanque | 28/12/2026 (%)","Alertas | saldo e ponto de pedido por unidade (L)"),
            "Alertas | saldo e ponto de pedido por unidade (L)","echarts_timeseries_bar",
            ["saldo_atual_unidade","ponto_unidade","lote_sugerido_unidade"],"unidade_alerta",True),
        ]
        charts=[]
        for antigos,*rest in novos:
            cand=[c for c in panel.slices if c.slice_name in antigos]
            exigir(len(cand)==1 and cand[0].datasource_id in allowed,"Gráfico não identificado: "+str(antigos))
            c=cand[0]
            exigir(any(d.id==central.id for d in c.dashboards) and
                    all(d.id in (panel.id,central.id) for d in c.dashboards),
                    "Gráfico compartilhado fora do painel 04 e Central.")
            charts.append(c)
        path=Path("/tmp")/("frota_reposicao_backup_"+datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")+".json")
        path.write_text(json.dumps({"charts":[{"id":c.id,"params":c.params,
            "slice_name":c.slice_name,"viz_type":c.viz_type,"datasource_id":c.datasource_id}
            for c in charts],"dashboards":[{"id":d.id,"position_json":d.position_json,
            "json_metadata":d.json_metadata} for d in (panel,central)]},ensure_ascii=False),encoding="utf-8")
        print("BACKUP:",path)
        try:
            if ds is None:
                ds=SqlaTable(database=banco,table_name=VIEW,schema="analytics")
                db.session.add(ds);db.session.flush()
            ds.fetch_metadata();ds.main_dttm_col="data"
            exigir(set(COLS)<={c.column_name for c in ds.columns},"Dataset incompleto.")
            ms={m.metric_name:m for m in ds.metrics}
            for name,(exp,label) in METRICAS.items():
                m=ms.get(name)
                if m is None:
                    m=SqlMetric(table_id=ds.id,metric_name=name,expression=exp,verbose_name=label)
                    db.session.add(m)
                else:m.expression=exp;m.verbose_name=label
            db.session.flush()
            for c,(_,title,viz,metrics,axis,fixo) in zip(charts,novos):
                p=json.loads(c.params or "{}")
                p.update({"slice_id":c.id,"datasource":f"{ds.id}__table","viz_type":viz,
                    "granularity_sqla":"data","x_axis":axis,"metrics":metrics,"groupby":[],
                    "y_axis_format":",.0f","color_scheme":"explodata","show_legend":True,
                    "show_value":fixo,"stack":None,"adhoc_filters":[],"extra_form_data":{},
                    "time_range":"2026-12-28 : 2026-12-29" if fixo else "No filter",
                    "orientation":"horizontal" if fixo else "vertical"})
                if not fixo:
                    p.pop("x_axis_sort",None);p.pop("x_axis_sort_asc",None)
                    p.update({"time_grain_sqla":"P1M","x_axis_time_format":"%m/%Y","row_limit":1000})
                else:p.update({"row_limit":100,"order_desc":True,"x_axis_sort":metrics[0],"x_axis_sort_asc":False})
                c.slice_name=title;c.viz_type=viz;c.datasource_id=ds.id;c.datasource_name=ds.table_name
                c.params=json.dumps(p,ensure_ascii=False)
                if hasattr(c,"query_context"):c.query_context=None
            db.session.flush()
            # Mantém IDs dos três gráficos: as abas e os seis painéis continuam
            # intactos. O filtro de unidade passa a alcançar também as compras.
            cores={"estoque_medio_base":"#555555","estoque_medio_planejado":"#E9BD38",
                "compras_mes":"#555555","recebimentos_mes":"#B89428","consumo_mes":"#E9BD38",
                "saldo_atual_unidade":"#E9BD38","ponto_unidade":"#555555","lote_sugerido_unidade":"#B94F32"}
            cores.update({METRICAS[k][1]:v for k,v in list(cores.items())})
            for dash in (panel,central):
                pos=json.loads(dash.position_json or "{}")
                names={c.id:c.slice_name for c in charts}
                for node in pos.values():
                    if isinstance(node,dict) and node.get("type")=="CHART":
                        m=node.get("meta",{})
                        if m.get("chartId") in names:m["sliceName"]=names[m["chartId"]]
                dash.position_json=json.dumps(pos,ensure_ascii=False)
                meta=json.loads(dash.json_metadata or "{}")
                # O Superset também pode armazenar shared_label_colors
                # como uma lista. Preserva esse formato e grava o mapa de cores
                # na chave label_colors, utilizada pelos gráficos.
                mapa=meta.get("label_colors")
                if not isinstance(mapa,dict):mapa={}
                mapa.update(cores)
                meta["label_colors"]=mapa
                compartilhadas=meta.get("shared_label_colors")
                if isinstance(compartilhadas,dict):
                    compartilhadas.update(cores)
                elif compartilhadas is None:
                    meta["shared_label_colors"]=dict(cores)
                for f in meta.get("native_filter_configuration",[]):
                    if f.get("filterType")=="filter_select" and f.get("name","").casefold().startswith("unidade"):
                        f["scope"]["excluded"]=[x for x in f["scope"].get("excluded",[]) if x!=charts[1].id]
                        f["chartsInScope"]=sorted(set(f.get("chartsInScope",[]))|{charts[1].id})
                dash.json_metadata=json.dumps(meta,ensure_ascii=False)
            db.session.commit()
        except Exception:
            db.session.rollback();raise
        print("ESTOQUE: 3 gráficos ajustados no painel 04 e na Central.")

def atualizar_fechamento(root):
    # Atualiza somente o inventário de objetos e arquivos permitidos pela
    # embalagem final. Mantém a conferência rígida dos dados aprovados.
    p=root/"fechar_frota_pro.py"
    exigir(p.is_file(),"Script de fechamento não encontrado.")
    s=p.read_text(encoding="utf-8-sig")
    marcador="# CENARIO_REPOSICAO_DEMO"
    if marcador not in s:
        old="SOURCE_DIRS="
        exigir(s.count(old)==1,"Versão de fechamento inesperada.")
        novo=(marcador+"\nDW.update({'fato_reposicao_demo','fato_pedido_demo'})\n"
             "ANALYTICS.add('vw_reposicao_demo')\nDEMO_FILES.add('melhorar_estoque.py')\n")
        s=s.replace(old,novo+old,1)
        old='    (share/"README.md").write_text(README,encoding="utf-8")'
        exigir(s.count(old)==1,"Ponto de documentação não encontrado.")
        extra="""    for nome in ("planejamento_reposicao.csv","pedidos_planejados.csv","aceite_reposicao.json"):
        origem=root/"demo"/nome
        if origem.is_file():shutil.copy2(origem,share/"demo"/nome)
"""
        s=s.replace(old,extra+old,1)
        s=s.replace("- PEPS: lotes e custos rastreáveis;", "- Reposição: cenário separado por unidade, prazo de dois dias, pontos nominais de 3.000/4.000 L, antecipação de risco e lote compatível com capacidade. Recebimentos hipotéticos não alteram o PEPS original. Alertas são recomendações, não pedidos reais.\n- PEPS: lotes e custos rastreáveis;",1)
        compile(s,str(p),"exec");p.write_text(s,encoding="utf-8")
    print("FECHAMENTO: inventário atualizado para o cenário de reposição.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--test",action="store_true");p.add_argument("--superset",action="store_true")
    p.add_argument("--dados",type=Path,default=Path(__file__).resolve().parent/"dados")
    a=p.parse_args()
    if a.superset:configurar_bi();return
    rows,pedidos,info=simular(a.dados)
    if a.test:return
    # Valida a existência do fechamento antes de escrever no banco.
    exigir((a.dados.parent/"fechar_frota_pro.py").is_file(),"Script de fechamento ausente.")
    carregar(rows,pedidos)
    gravar(a.dados.parent/"planejamento_reposicao.csv",COLS,rows)
    gravar(a.dados.parent/"pedidos_planejados.csv",PCOLS,pedidos)
    (a.dados.parent/"aceite_reposicao.json").write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding="utf-8")
    dest="/tmp/melhorar_estoque.py"
    subprocess.run(["docker","cp",str(Path(__file__).resolve()),f"{BI}:{dest}"],check=True)
    subprocess.run(["docker","exec",BI,"python",dest,"--superset"],check=True)
    atualizar_fechamento(a.dados.parent)
    print("APROVADO: estoque mensal, reposição e alertas. Rode o fechamento para atualizar o ZIP.")

if __name__=="__main__":main()
