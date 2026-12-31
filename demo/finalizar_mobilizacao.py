# -*- coding: utf-8 -*-
"""Frota Pró | 06 — Mobilização e histórico de alocação, exclusivamente DEMO.

Combina viagens (diesel do cavalo mecânico) e trabalho do equipamento transferido
em uma view analítica de grãos identificados. Não modifica fatos, abastecimentos,
PEPS, integração de abastecimento ou os cinco painéis anteriores. Não gera novos dados.
Execução: python demo/finalizar_mobilizacao.py
Teste local: python demo/finalizar_mobilizacao.py --test --dados demo/dados
"""
import argparse
import csv
import json
import subprocess
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from uuid import uuid4

PG = "frota_pro_demo_validado"
BI = "frota_pro_demo_bi"
BANCO = "Frota Pro Demo"
SLUG = "frota-pro-mobilizacao"
VIEW = "vw_mobilizacao_gerencial"
KPI = "big_number_total"
BAR = "echarts_timeseries_bar"
HIST = "2025-01-01 : 2026-12-29"

# UNION ALL conserva os dois tipos de evento sem juntar viagens a todos
# os abastecimentos da alocação. Isso evita multiplicação de litros e custos.
SQL = """
BEGIN;
DO $$ BEGIN
  IF current_database() <> 'frota_demo' OR current_user <> 'demo' THEN
    RAISE EXCEPTION 'Banco nao autorizado: esperado frota_demo/demo';
  END IF;
END $$;

CREATE OR REPLACE VIEW analytics.vw_mobilizacao_gerencial AS
SELECT m.data::date AS data, m.equipamento_transportado::text AS equipamento,
       m.destino::text AS unidade, m.origem::text AS origem,
       m.destino::text AS destino, m.veiculo::text AS veiculo,
       'TRANSPORTE'::text AS tipo_registro, m.mobilizacao_id::text AS mobilizacao_id,
       m.km_carregado::numeric AS km_carregado, m.km_vazio::numeric AS km_vazio,
       m.km_total::numeric AS km_total,
       m.litros::numeric AS litros_transporte, m.custo_diesel::numeric AS custo_transporte,
       0::numeric AS horas_operacao, 0::numeric AS litros_operacao,
       0::numeric AS referencia_operacao, 0::numeric AS custo_operacao,
       NULL::date AS inicio_alocacao, NULL::date AS fim_alocacao
FROM analytics.vw_mobilizacao m
UNION ALL
SELECT o.data::date, o.equipamento::text, o.unidade::text, NULL::text,
       NULL::text, NULL::text, 'OPERACAO'::text, NULL::text,
       0::numeric, 0::numeric, 0::numeric, 0::numeric, 0::numeric,
       o.horas::numeric, o.litros::numeric, o.referencia_litros::numeric,
       o.custo::numeric, a.inicio::date, a.fim::date
FROM gold.operacao o
JOIN gold.alocacoes a
  ON a.equipamento = o.equipamento AND a.unidade = o.unidade
  AND o.data::date BETWEEN a.inicio::date AND a.fim::date
WHERE EXISTS (SELECT 1 FROM analytics.vw_mobilizacao m
              WHERE m.equipamento_transportado::text = o.equipamento);

-- Valida integridade por chave e por totais antes de confirmar a view.
DO $$ BEGIN
  IF EXISTS (SELECT data,equipamento FROM analytics.vw_mobilizacao_gerencial
             WHERE tipo_registro='OPERACAO' GROUP BY data,equipamento HAVING count(*)<>1) THEN
    RAISE EXCEPTION 'Alocacoes duplicadas';
  END IF;
  IF (SELECT count(*) FROM analytics.vw_mobilizacao_gerencial WHERE tipo_registro='OPERACAO')
     <> (SELECT count(*) FROM gold.operacao o WHERE EXISTS
           (SELECT 1 FROM analytics.vw_mobilizacao m
            WHERE m.equipamento_transportado::text=o.equipamento)) THEN
    RAISE EXCEPTION 'Jornadas com alocacao ausente ou incorreta';
  END IF;
  IF EXISTS (
      SELECT count(*),sum(km_total),sum(litros_transporte),sum(custo_transporte)
      FROM analytics.vw_mobilizacao_gerencial WHERE tipo_registro='TRANSPORTE'
      EXCEPT
      SELECT count(*),sum(km_total::numeric),sum(litros::numeric),sum(custo_diesel::numeric)
      FROM analytics.vw_mobilizacao) THEN
    RAISE EXCEPTION 'Totais de transporte diferentes da origem';
  END IF;
  IF EXISTS (
      SELECT sum(horas_operacao),sum(litros_operacao),sum(custo_operacao)
      FROM analytics.vw_mobilizacao_gerencial WHERE tipo_registro='OPERACAO'
      EXCEPT
      SELECT sum(o.horas::numeric),sum(o.litros::numeric),sum(o.custo::numeric)
      FROM gold.operacao o WHERE EXISTS
          (SELECT 1 FROM analytics.vw_mobilizacao m
           WHERE m.equipamento_transportado::text=o.equipamento)) THEN
    RAISE EXCEPTION 'Totais de operacao diferentes da origem';
  END IF;
END $$;
COMMIT;
SELECT tipo_registro, count(*) AS registros, sum(horas_operacao) AS horas,
       sum(km_total) AS km, sum(litros_transporte) AS diesel_transporte,
       sum(litros_operacao) AS diesel_operacao,
       sum(custo_transporte) AS custo_transporte, sum(custo_operacao) AS custo_operacao
FROM analytics.vw_mobilizacao_gerencial GROUP BY tipo_registro ORDER BY tipo_registro;
"""

# Métricas agregadas: razões de somas, não média de razões individuais.
METRICAS = {
    "viagens": ("COUNT(DISTINCT mobilizacao_id)", "Viagens"),
    "distancia": ("COALESCE(SUM(km_total),0)", "Distância total"),
    "diesel_transporte": ("COALESCE(SUM(litros_transporte),0)", "Diesel do transporte"),
    "valor_transporte": ("COALESCE(SUM(custo_transporte),0)", "Custo diesel transporte"),
    "horas_trabalho": ("COALESCE(SUM(horas_operacao),0)", "Horas trabalhadas"),
    "diesel_trabalho": ("COALESCE(SUM(litros_operacao),0)", "Diesel da operação"),
    "valor_trabalho": ("COALESCE(SUM(custo_operacao),0)", "Custo diesel operação"),
    "lh_real": ("SUM(litros_operacao)/NULLIF(SUM(horas_operacao),0)", "Real (L/h)"),
    "lh_ref": ("SUM(referencia_operacao)/NULLIF(SUM(horas_operacao),0)", "Referência (L/h)"),
    "dias_alocacao": ("COUNT(DISTINCT (data,equipamento))", "Dias-equipamento alocados"),
    "distancia_carregado": ("SUM(km_carregado)", "Carregado"),
    "distancia_vazio": ("SUM(km_vazio)", "Vazio"),
}
KPIS = [
    ("Mobilizações registradas", "viagens", ",.0f", "Viagens interunidades", "TRANSPORTE"),
    ("Distância da prancha (km)", "distancia", ",.0f", "Carregado + retorno vazio", "TRANSPORTE"),
    ("Diesel da prancha (L)", "diesel_transporte", ",.0f", "Cavalo mecânico", "TRANSPORTE"),
    ("Custo diesel do transporte", "valor_transporte", "$,.2f", "Somente combustível PEPS", "TRANSPORTE"),
    ("Horas do equipamento alocado", "horas_trabalho", ",.1f", "Horímetro / jornada", "OPERACAO"),
    ("Diesel do equipamento (L)", "diesel_trabalho", ",.0f", "Todos os registros de operação", "OPERACAO"),
    ("Custo diesel da operação", "valor_trabalho", "$,.2f", "Sem diesel da prancha", "OPERACAO"),
    ("Consumo do equipamento (L/h)", "lh_real", ",.2f", "Litros / horas trabalhadas", "OPERACAO"),
]

def exigir(cond, msg):
    if not cond:
        raise RuntimeError(msg)

def dumps(x):
    return json.dumps(x, ensure_ascii=False)

def params(c):
    return json.loads(c.params or "{}")

def formulario(base, cid, ds, viz, ms, fmt, grupo, subtitulo=""):
    """Usa o mesmo modelo de gráficos ECharts já renderizado no Executivo."""
    p = deepcopy(base)
    p.update({"slice_id":cid, "datasource":f"{ds}__table", "viz_type":viz,
              "granularity_sqla":"data", "time_range":"No filter",
              "color_scheme":"explodata", "y_axis_format":fmt,
              "extra_form_data":{}, "adhoc_filters":[
                  {"expressionType":"SQL","clause":"WHERE",
                   "sqlExpression":f"tipo_registro = '{grupo}'",
                   "filterOptionName":"filter-tipo-"+grupo.lower()}]})
    if viz==KPI:
        p["metric"],p["subheader"]=ms[0],subtitulo
        p.pop("metrics",None)
    else:
        p.pop("metric",None)
        p.update({"metrics":ms,"x_axis":"unidade","groupby":[],
                  "row_limit":100,"order_desc":True,"stack":None,
                  "show_value":True,"show_legend":len(ms)>1,
                  "x_axis_sort":ms[0],"x_axis_sort_asc":False})
    return p

def layout(charts, titulo):
    p={"DASHBOARD_VERSION_KEY":"v2",
       "ROOT_ID":{"id":"ROOT_ID","type":"ROOT","children":["GRID_ID"]},
       "GRID_ID":{"id":"GRID_ID","type":"GRID","children":[],"parents":["ROOT_ID"]},
       "HEADER_ID":{"id":"HEADER_ID","type":"HEADER","meta":{"text":titulo}}}
    for i,(linha,w,h) in enumerate([(charts[:4],3,18),(charts[4:8],3,18),
                                      (charts[8:10],6,60),(charts[10:12],6,60)],1):
        rid=f"ROW-MOB-{i}"
        p["GRID_ID"]["children"].append(rid)
        p[rid]={"id":rid,"type":"ROW","children":[],"parents":["ROOT_ID","GRID_ID"],
                "meta":{"background":"BACKGROUND_TRANSPARENT"}}
        for c in linha:
            cid=f"CHART-{c.id}"
            exigir(cid not in p,"Gráfico duplicado.")
            p[rid]["children"].append(cid)
            p[cid]={"id":cid,"type":"CHART","children":[],"parents":["ROOT_ID","GRID_ID",rid],
                    "meta":{"chartId":c.id,"sliceName":c.slice_name,"width":w,"height":h}}
    return p

def filtros(fonte, ds, ids, operacao):
    """Período, unidade e equipamento filtram ambos os conjuntos.
    Origem e veículo não se aplicam aos apontamentos de trabalho."""
    t=next(f for f in fonte if f["filterType"]=="filter_time")
    s=next(f for f in fonte if f["filterType"]=="filter_select")
    out=[]
    for nome,modelo,col,ex in [
        ("Período",t,None,[]),("Unidade (destino / operação)",s,"unidade",[]),
        ("Equipamento transportado",s,"equipamento",[]),
        ("Origem da mobilização",s,"origem",operacao),
        ("Veículo de transporte",s,"veiculo",operacao)]:
        f=deepcopy(modelo)
        f.update({"id":"NATIVE_FILTER-"+uuid4().hex,"name":nome,
                  "cascadeParentIds":[],"scope":{"rootPath":["ROOT_ID"],"excluded":ex},
                  "chartsInScope":[i for i in ids if i not in ex],"tabsInScope":[]})
        if col is None:
            f["defaultDataMask"]={"extraFormData":{"time_range":HIST},
                                  "filterState":{"value":HIST},"ownState":{}}
        else:
            f["targets"]=[{"datasetId":ds,"column":{"name":col}}]
            f["defaultDataMask"]={"extraFormData":{},"filterState":{},"ownState":{}}
        out.append(f)
    return out

def configurar():
    from superset.app import create_app
    app=create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
        from superset.connectors.sqla.models import SqlaTable,SqlMetric
        banco=db.session.query(Database).filter_by(database_name=BANCO).one()
        antigo=db.session.query(SqlaTable).filter_by(database_id=banco.id,
                    schema="analytics",table_name="vw_mobilizacao").one()
        ds=db.session.query(SqlaTable).filter_by(database_id=banco.id,
                    schema="analytics",table_name=VIEW).one_or_none()
        fonte=db.session.query(Dashboard).filter_by(slug="frota-pro-executivo").one()
        painel=db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if painel is None:
            candidatos=[d for d in db.session.query(Dashboard).all()
                        if (d.dashboard_title or "").casefold() in
                        ("frota pro | 06 - mobilizacao","frota pro | 06 - mobilização")]
            exigir(len(candidatos)==1,"Painel 06 não encontrado inequivocamente.")
            painel=candidatos[0]
        anteriores=list(painel.slices)
        permitidos={antigo.id,ds.id if ds else None}
        exigir(anteriores and all(c.datasource_type=="table" and c.datasource_id in permitidos
                                  for c in anteriores),"Painel 06 não pertence ao demo esperado.")
        fs_base=json.loads(fonte.json_metadata or "{}").get("native_filter_configuration") or []
        exigir(any(f.get("filterType")=="filter_time" for f in fs_base)
                and any(f.get("filterType")=="filter_select" for f in fs_base),
                "Filtros do Executivo não localizados.")
        bases={v:params(next(c for c in fonte.slices if c.viz_type==v)) for v in (KPI,BAR)}
        # Preserva metadados para recuperação. Outros painéis não são regravados.
        backup=Path("/tmp")/("frota_mobilizacao_backup_"+datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")+".json")
        backup.write_text(dumps({"dashboard_id":painel.id,"position_json":painel.position_json,
              "json_metadata":painel.json_metadata,"css":painel.css,"description":painel.description,
              "charts":[{"id":c.id,"slice_name":c.slice_name,"params":c.params,
                         "datasource_id":c.datasource_id} for c in anteriores]}),encoding="utf-8")
        print("BACKUP:",backup,flush=True)
        try:
            if ds is None:
                ds=SqlaTable(table_name=VIEW,schema="analytics",database=banco)
                db.session.add(ds);db.session.flush()
            ds.fetch_metadata();ds.main_dttm_col="data"
            obrig={"data","unidade","equipamento","origem","veiculo","tipo_registro",
                   "mobilizacao_id","km_total","litros_transporte","custo_transporte",
                   "horas_operacao","litros_operacao","custo_operacao","referencia_operacao"}
            exigir(obrig<={c.column_name for c in ds.columns},"Dataset incompleto.")
            exist={m.metric_name:m for m in ds.metrics}
            for nome,(expr,label) in METRICAS.items():
                m=exist.get(nome)
                if m is None:
                    m=SqlMetric(table_id=ds.id,metric_name=nome,expression=expr,verbose_name=label)
                    db.session.add(m)
                else:
                    m.expression=expr;m.verbose_name=label
            db.session.flush()
            charts=[];op_ids=[];usados=set()
            def montar(titulo,viz,ms,fmt,grupo,sub=""):
                # Só reutiliza charts gerenciais exclusivos deste painel.
                c=next((c for c in anteriores if c.datasource_id==ds.id and c.id not in usados
                        and c.slice_name==titulo and not any(d.id!=painel.id for d in c.dashboards)),None)
                if c is None:
                    c=Slice(slice_name=titulo,viz_type=viz,datasource_type="table",
                            datasource_id=ds.id,datasource_name=ds.table_name,params="{}")
                    c.owners=list(painel.owners);db.session.add(c);db.session.flush()
                c.params=dumps(formulario(bases[viz],c.id,ds.id,viz,ms,fmt,grupo,sub))
                c.viz_type=viz
                if hasattr(c,"query_context"):c.query_context=None
                charts.append(c);usados.add(c.id)
                if grupo=="OPERACAO":op_ids.append(c.id)
            for title,m,fmt,sub,g in KPIS:montar(title,KPI,[m],fmt,g,sub)
            montar("Diesel do transporte | custo por destino (R$)",BAR,
                   ["valor_transporte"],"$,.2f","TRANSPORTE")
            montar("Permanência | dias-equipamento por unidade",BAR,
                   ["dias_alocacao"],",.0f","OPERACAO")
            montar("Consumo operacional real e referência por unidade (L/h)",BAR,
                   ["lh_real","lh_ref"],",.2f","OPERACAO")
            montar("Diesel do equipamento | custo por unidade (R$)",BAR,
                   ["valor_trabalho"],"$,.2f","OPERACAO")
            ids=[c.id for c in charts]
            exigir(len(ids)==12 and len(set(ids))==12,"Layout incompleto.")
            meta=json.loads(painel.json_metadata or "{}")
            cores={}
            for k,v in [("valor_transporte","#E9BD38"),("dias_alocacao","#555555"),
                        ("lh_real","#E9BD38"),("lh_ref","#555555"),("valor_trabalho","#E9BD38")]:
                cores[k]=v;cores[METRICAS[k][1]]=v
            meta.update({"color_scheme":"explodata","label_colors":cores,
                         "shared_label_colors":cores,"chart_configuration":{}})
            painel.position_json=dumps(layout(charts,painel.dashboard_title))
            painel.json_metadata=dumps(meta)
            painel.css=fonte.css
            painel.slices=charts;db.session.flush()
            # Primeiro associa gráficos. Depois grava filtros, evitando a limpeza
            # automática observada nas versões anteriores do painel.
            fs=filtros(fs_base,ds.id,ids,op_ids)
            meta=json.loads(painel.json_metadata or "{}")
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta)
            painel.description=("Dados sintéticos. Histórico de alocação e mobilização do equipamento "
                "transferido; consumo de operação separado do combustível da prancha. "
                "Unidade representa destino do transporte ou local onde o equipamento trabalhou. "
                "Custos somente de diesel PEPS; não incluem frete, pedágios ou mão de obra. "
                "Permanência em dias de calendário no intervalo selecionado.")
            pid=painel.id;slug=painel.slug
            db.session.commit()
        except Exception:
            db.session.rollback();raise
        db.session.expire_all()
        painel=db.session.query(Dashboard).filter_by(id=pid).one()
        meta=json.loads(painel.json_metadata or "{}")
        if len(meta.get("native_filter_configuration") or [])!=5:
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta);db.session.commit();db.session.expire_all()
            painel=db.session.query(Dashboard).filter_by(id=pid).one()
        exigir(len(json.loads(painel.json_metadata or "{}").get("native_filter_configuration",[]))==5,
               "Filtros não persistidos.")
        exigir({c.id for c in painel.slices}==set(ids),"Gráficos não persistidos.")
        print("PAINEL 06: 8 indicadores, 4 gráficos, 5 filtros.")
        print("Dashboard: /superset/dashboard/"+slug+"/")
        # Inventário final dos seis dashboards; somente leitura.
        print("=== INVENTÁRIO FINAL FROTA PRÓ ===")
        for d in sorted(db.session.query(Dashboard).all(),key=lambda x:x.dashboard_title or ""):
            if (d.dashboard_title or "").startswith("Frota Pro | 0"):
                f=json.loads(d.json_metadata or "{}").get("native_filter_configuration") or []
                print(f"{d.dashboard_title} | {len(d.slices)} gráficos | {len(f)} filtros")

def ler(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def testar(p):
    """Verifica todas as alocações e os totais sem conectar ao banco."""
    from types import SimpleNamespace as NS
    h=ler(p/"operacao.csv");a=ler(p/"alocacoes.csv");m=ler(p/"mobilizacoes.csv")
    equipamentos={x["equipamento"] for x in m}
    index={(x["data"],x["equipamento"]):x for x in h}
    totais=defaultdict(lambda:[D(0),D(0),D(0),0])
    for x in h:
        if x["equipamento"] not in equipamentos:continue
        match=[v for v in a if v["equipamento"]==x["equipamento"]
               and v["inicio"]<=x["data"]<=v["fim"]]
        exigir(len(match)==1 and match[0]["unidade"]==x["unidade"],"Alocação divergente.")
        t=totais[x["unidade"]]
        for i,k in enumerate(("horas","litros","custo")):t[i]+=D(x[k])
        t[3]+=1
    l=custo=km=D(0)
    for x in m:
        v=index[x["data"],x["veiculo"]]
        dist=D(x["km_carregado"])+D(x["km_vazio"])
        exigir(dist==D(v["km"]),"Distância de transporte divergente.")
        km+=dist;l+=D(v["litros"]);custo+=D(v["custo"])
    print("VIAGENS:",len(m),"KM:",km,"L:",l,"PEPS:",custo)
    for unidade,v in sorted(totais.items()):
        print(unidade,"horas:",v[0],"litros:",v[1],"custo:",v[2],"dias:",v[3])
    print("OPERAÇÃO:",[sum(v[i] for v in totais.values()) for i in range(4)])
    cs=[NS(id=i,slice_name=str(i)) for i in range(1,13)]
    lay=layout(cs,"Teste")
    exigir(all(sum(lay[c]["meta"]["width"] for c in lay[r]["children"])==12
               for r in lay["GRID_ID"]["children"]),"Layout inválido.")
    op=[5,6,7,8,10,11,12]
    fs=filtros([{"filterType":"filter_time"},{"filterType":"filter_select"}],1,list(range(1,13)),op)
    exigir(len(fs)==5 and fs[3]["scope"]["excluded"]==op and len(fs[1]["chartsInScope"])==12,
           "Escopo inválido.")
    print("APROVADO: alocações, distâncias, layout e escopo dos filtros.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--superset",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--test",action="store_true")
    p.add_argument("--dados",type=Path,default=Path(__file__).resolve().parent/"dados")
    args=p.parse_args()
    if args.superset:
        configurar();return
    testar(args.dados)
    if args.test:return
    # Confirma que são os dois containers demo conhecidos antes de aplicar.
    for nome in (PG,BI):
        info=json.loads(subprocess.check_output(["docker","inspect",nome],text=True))[0]
        exigir(info["State"]["Running"],f"Container {nome} não está ativo.")
        if nome==PG:
            env=dict(x.split("=",1) for x in info["Config"]["Env"] if "=" in x)
            exigir(env.get("POSTGRES_DB")=="frota_demo" and env.get("POSTGRES_USER")=="demo",
                   "Banco demonstrativo não confirmado.")
    # UTF-8 e ON_ERROR_STOP: erro de SQL interrompe o script, sem DDL em outros bancos.
    subprocess.run(["docker","exec","-i",PG,"psql","-U","demo","-d","frota_demo",
                    "-v","ON_ERROR_STOP=1","-P","pager=off"],input=SQL.encode("utf-8"),check=True)
    alvo="/tmp/finalizar_mobilizacao.py"
    subprocess.run(["docker","cp",str(Path(__file__).resolve()),f"{BI}:{alvo}"],check=True)
    subprocess.run(["docker","exec",BI,"python",alvo,"--superset"],check=True)
    print("CONCLUÍDO: painel 06 configurado. Base e demais painéis preservados.")

if __name__=="__main__":
    main()
