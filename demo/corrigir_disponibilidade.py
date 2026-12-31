# -*- coding: utf-8 -*-
"""Frota Pró — cenário DEMONSTRATIVO de evolução da manutenção.

Preserva os CSVs, o Gold, o DW original, a integração operacional e os demais painéis.
Acrescenta somente uma fato de jornada gerencial, uma view e o dataset do painel 05.
A intervenção simulada começa em janeiro/2026; não é evidência de ganho real.

Uso no Windows: python demo/corrigir_disponibilidade.py
Teste sem banco: python demo/corrigir_disponibilidade.py --test --dados demo/dados
"""
import argparse
import csv
import hashlib
import json
import os
import random
import subprocess
import sys
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from uuid import uuid4

BANCO = "Frota Pro Demo"
EXEC = "frota-pro-executivo"
SLUG = "frota-pro-disponibilidade"
SUAVE = "echarts_timeseries_smooth"
BAR = "echarts_timeseries_bar"
KPI = "big_number_total"
PERIODO = "2026-12-01 : 2026-12-29"
HISTORICO = "2025-01-01 : 2026-12-29"
VIEW = "vw_disponibilidade_gerencial"
PG = "frota_pro_demo_validado"
BI = "frota_pro_demo_bi"
CENT = D("0.01")
ZERO = D(0)

# Premissas fictícias: manutenção reativa em 2025, adoção progressiva do
# controle em 2026, com recaídas (não uma curva artificialmente perfeita).
# Índices são probabilidades de um evento adicional no tempo não trabalhado,
# não taxas de indisponibilidade medidas.
RISCO_MENSAL = {
    2025: [.56,.59,.66,.61,.64,.57,.69,.63,.58,.66,.70,.62],
    2026: [.57,.54,.48,.50,.40,.33,.38,.28,.32,.24,.22,.20],
}
RISCO_UNIDADE = {"UN-01": .78, "UN-02": 1.08, "UN-03": 1.00,
                 "UN-04": .90, "UN-05": 1.23}
RISCO_TIPO = {"CR":1.10,"ES":1.15,"CA":1.05,"RO":1.18,"PH":1.10,
              "PN":.90,"CP":1.05,"CO":.75,"TR":.85,"PR":.80}
RESERVA = {"CR":.07,"ES":.12,"CA":.20,"RO":.65,"PH":.25,
           "PN":.30,"CP":.30,"CO":.35,"TR":.50,"PR":.10}
COLS = ["data","equipamento","unidade","modelo","tipo",
        "horas_programadas","horas_trabalhadas","horas_corretiva_original",
        "horas_preventiva","horas_corretiva","horas_disponiveis",
        "horas_reserva","horas_espera","horas_ociosas","fase","motivo_cenario"]
KPIS = [
    ("Horas programadas","horas_programadas",",.1f","Jornada da frota"),
    ("Horas trabalhadas","horas_trabalhadas",",.1f","Apontamento preservado"),
    ("Manutenção corretiva (h)","horas_corretiva",",.1f","Cenário simulado"),
    ("Manutenção preventiva (h)","horas_preventiva",",.1f","Cenário simulado"),
    ("Reserva operacional (h)","horas_reserva",",.1f","Equipamento disponível em reserva"),
    ("Espera operacional (h)","horas_espera",",.1f","Disponível, sem trabalho ou reserva"),
    ("Disponibilidade da frota (%)","disponibilidade_pct",",.2f","Disponíveis / programadas"),
    ("Utilização das disponíveis (%)","utilizacao_pct",",.2f","Trabalhadas / disponíveis"),
]
EXPRESSOES = {
    k: (f"SUM({k})",label) for k,label in [
        ("horas_programadas","Horas programadas"),
        ("horas_trabalhadas","Horas trabalhadas"),
        ("horas_corretiva","Corretiva"),
        ("horas_preventiva","Preventiva"),
        ("horas_reserva","Reserva operacional"),
        ("horas_espera","Espera operacional"),
        ("horas_ociosas","Ociosidade total"),
        ("horas_disponiveis","Horas disponíveis"),
    ]
}
EXPRESSOES.update({
    "disponibilidade_pct":("100.0 * SUM(horas_disponiveis) / NULLIF(SUM(horas_programadas),0)","Disponibilidade"),
    "utilizacao_pct":("100.0 * SUM(horas_trabalhadas) / NULLIF(SUM(horas_disponiveis),0)","Utilização"),
    "corretiva_pct":("100.0 * SUM(horas_corretiva) / NULLIF(SUM(horas_programadas),0)","Corretiva / jornada"),
    "preventiva_pct":("100.0 * SUM(horas_preventiva) / NULLIF(SUM(horas_programadas),0)","Preventiva / jornada"),
})

def exigir(condicao, mensagem):
    if not condicao:
        raise RuntimeError(mensagem)

def ler(arq):
    with arq.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def hashes(pasta):
    # Prova de que a base aprovada não foi regravada.
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(pasta.glob("*")) if p.is_file()}

def arred(x):
    return D(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)

def gerar(pasta):
    antes=hashes(pasta)
    frota={x["id"]:x for x in ler(pasta/"equipamentos.csv")}
    origem=ler(pasta/"operacao.csv")
    exigir(len(frota)==50 and len(origem)==36350,
           "Base diferente da versão aprovada (50 equipamentos, 36.350 registros).")
    r=random.Random(82026)
    saida=[]
    chaves=set()
    for x in sorted(origem,key=lambda v:(v["data"],v["equipamento"])):
        d=date.fromisoformat(x["data"])
        e=frota[x["equipamento"]]
        tp=e["tipo"]
        un=x["unidade"]
        prog,trab,corr0=(arred(x[k]) for k in ("programadas","horas","corretiva"))
        saldo=prog-trab-corr0
        exigir(saldo>=0 and corr0>=0 and trab>=0,"Jornada de origem inválida.")
        exigir((x["data"],x["equipamento"]) not in chaves,"Apontamento duplicado.")
        chaves.add((x["data"],x["equipamento"]))
        # Intervenção gradual: a preventiva ganha espaço em 2026.
        # Não há trabalho fictício, parada em dia não programado ou horas extras.
        prev=ZERO
        adicional=ZERO
        if saldo>0:
            prob_prev=.045 if d.year==2025 else .12 + .085*(d.month-1)/11
            # Intervalo de manutenção por ocorrência; cabe na folga existente.
            if r.random()<prob_prev:
                prev=min(saldo,arred(r.uniform(.8,2.5)))
            saldo-=prev
            risco=min(.88,RISCO_MENSAL[d.year][d.month-1]*RISCO_UNIDADE[un]*RISCO_TIPO[tp])
            if saldo>0 and r.random()<risco:
                frac=r.uniform(.48,.98) if d.year==2025 else r.uniform(.32,.87)
                adicional=min(saldo,arred(float(saldo)*frac))
            saldo-=adicional
        corr=corr0+adicional
        disp=prog-corr-prev
        reserva=min(saldo,arred(float(disp)*RESERVA[tp]))
        espera=saldo-reserva
        exigir(prog==trab+corr+prev+reserva+espera
               and disp==trab+reserva+espera
               and min(prev,corr,disp,reserva,espera)>=0,
               "Falha de conservação das horas.")
        motivo=("CORRETIVA_SIMULADA" if adicional else "SEM_CORRETIVA_ADICIONAL")
        if prev: motivo+=";PREVENTIVA_SIMULADA"
        saida.append(dict(zip(COLS,[x["data"],x["equipamento"],un,e["modelo"],tp,
                     prog,trab,corr0,prev,corr,disp,reserva,espera,reserva+espera,
                     "BASE_REATIVA_2025" if d.year==2025 else "CONTROLE_SIMULADO_2026",motivo])))
    exigir(antes==hashes(pasta),"Arquivos originais alterados.")
    # Consolidação por ano e mês com denominadores ponderados.
    agg=defaultdict(lambda:defaultdict(D))
    for x in saida:
        for chave in (x["data"][:4],x["data"][:7]):
            for k in COLS[5:14]:
                agg[chave][k]+=x[k]
    def taxa(a,k): return 100*a[k]/a["horas_programadas"]
    exigir(taxa(agg["2026"],"horas_corretiva")<taxa(agg["2025"],"horas_corretiva")
           and taxa(agg["2026"],"horas_disponiveis")>taxa(agg["2025"],"horas_disponiveis")
           and taxa(agg["2026"],"horas_preventiva")>taxa(agg["2025"],"horas_preventiva"),
           "Cenário não demonstra a evolução esperada.")
    for chave in sorted(agg):
        a=agg[chave]
        print(f"{chave}: disp. {taxa(a,'horas_disponiveis'):.2f}% | "
              f"corr. {a['horas_corretiva']:.2f} h ({taxa(a,'horas_corretiva'):.2f}%) | "
              f"prev. {a['horas_preventiva']:.2f} h | "
              f"util. {100*a['horas_trabalhadas']/a['horas_disponiveis']:.2f}%")
    print("VALIDADO: horas originais de trabalho e jornada preservadas; CSVs intactos.")
    return saida

def executar(*args):
    return subprocess.check_output(args,text=True,encoding="utf-8",errors="replace").strip()

def carregar(rows):
    import psycopg
    # A conexão é determinada exclusivamente pelo container de demo conhecido.
    # Não lê .env da operação real. A senha não é impressa ou armazenada.
    info=json.loads(executar("docker","inspect",PG))[0]
    env=dict(v.split("=",1) for v in info["Config"]["Env"] if "=" in v)
    exigir(info["State"]["Running"] and env.get("POSTGRES_DB")=="frota_demo"
           and env.get("POSTGRES_USER")=="demo","Container de demonstração não confirmado.")
    portas=info["NetworkSettings"]["Ports"].get("5432/tcp") or []
    local=[v["HostPort"] for v in portas if v["HostIp"]=="127.0.0.1"]
    exigir(len(local)==1,"Porta exclusiva 127.0.0.1 do demo não encontrada.")
    with psycopg.connect(host="127.0.0.1",port=int(local[0]),dbname="frota_demo",
                         user="demo",password=env.get("POSTGRES_PASSWORD") or os.environ["FROTA_DEMO_PASSWORD"]) as con:
        with con.cursor() as cur:
            cur.execute("SELECT current_database(), current_user")
            exigir(cur.fetchone()==("frota_demo","demo"),"Banco/usuário incorreto.")
            # Compara cada linha da origem no banco, não só os totais.
            cur.execute("""SELECT data::date::text,equipamento,unidade,
                                  programadas::numeric,horas::numeric,corretiva::numeric
                           FROM gold.operacao ORDER BY data,equipamento""")
            atual=cur.fetchall()
            esperado=[tuple(x[k] for k in ("data","equipamento","unidade","horas_programadas",
                                          "horas_trabalhadas","horas_corretiva_original")) for x in rows]
            exigir(atual==esperado,"CSV e Gold divergem. Nenhuma alteração aplicada.")
            # Totais de controle dos relatórios existentes.
            def controle():
                consultas=[
                    "SELECT count(*),sum(litros::numeric),sum(valor::numeric) FROM gold.movimentos",
                    "SELECT count(*),sum(litros::numeric),sum(valor::numeric) FROM gold.estoque",
                    "SELECT count(*),sum(toneladas::numeric),sum(meta::numeric) FROM gold.producao",
                    "SELECT count(*),sum(litros::numeric),sum(custo::numeric) FROM gold.operacao",
                    "SELECT count(*),sum(litros::numeric),sum(litros::numeric*preco::numeric) FROM gold.peps_lotes",
                ]
                result=[]
                for q in consultas:
                    cur.execute(q); result.append(cur.fetchone())
                return result
            original=controle()
            # A única tabela regravável é esta fato nova, de cenário gerencial.
            # Toda a carga é atômica: falha => rollback.
            cur.execute("""CREATE TABLE IF NOT EXISTS dw.fato_jornada_demo (
                data date NOT NULL, equipamento text NOT NULL, unidade text NOT NULL,
                modelo text NOT NULL, tipo text NOT NULL,
                horas_programadas numeric(12,2) NOT NULL,
                horas_trabalhadas numeric(12,2) NOT NULL,
                horas_corretiva_original numeric(12,2) NOT NULL,
                horas_preventiva numeric(12,2) NOT NULL,
                horas_corretiva numeric(12,2) NOT NULL,
                horas_disponiveis numeric(12,2) NOT NULL,
                horas_reserva numeric(12,2) NOT NULL,
                horas_espera numeric(12,2) NOT NULL,
                horas_ociosas numeric(12,2) NOT NULL,
                fase text NOT NULL, motivo_cenario text NOT NULL,
                PRIMARY KEY(data,equipamento),
                CHECK(horas_programadas=horas_trabalhadas+horas_corretiva+horas_preventiva+horas_reserva+horas_espera),
                CHECK(horas_disponiveis=horas_trabalhadas+horas_reserva+horas_espera),
                CHECK(horas_corretiva>=horas_corretiva_original),
                CHECK(LEAST(horas_programadas,horas_trabalhadas,horas_corretiva_original,
                       horas_preventiva,horas_corretiva,horas_disponiveis,horas_reserva,horas_espera)>=0),
                CHECK(horas_ociosas=horas_reserva+horas_espera)
            )""")
            cur.execute("TRUNCATE dw.fato_jornada_demo")
            with cur.copy("COPY dw.fato_jornada_demo ("+",".join(COLS)+") FROM STDIN") as cp:
                for x in rows: cp.write_row(tuple(x[k] for k in COLS))
            cur.execute("CREATE OR REPLACE VIEW analytics.vw_disponibilidade_gerencial AS SELECT "+",".join(COLS)+" FROM dw.fato_jornada_demo")
            cur.execute("SELECT count(*) FROM analytics.vw_disponibilidade_gerencial")
            exigir(cur.fetchone()[0]==len(rows),"Contagem diferente.")
            exigir(controle()==original,"Totais existentes divergiram: rollback.")
    print("POSTGRESQL APROVADO: somente fato_jornada_demo e view gerencial atualizadas.")

def dumps(obj):
    return json.dumps(obj, ensure_ascii=False)


def params(c):
    return json.loads(c.params or "{}")


def filtro_metrica(metrica):
    """Exclui registros sem corretiva no ranking; não altera os dados."""
    return [{"expressionType": "SQL", "clause": "WHERE",
             "sqlExpression": "horas_corretiva > 0",
             "filterOptionName": "filter-disponibilidade-corretiva"}] if metrica == "corretiva" else []


def form(base, cid, ds, tipo, ms, fmt, subtitle="", axis=None, metrica=None, limite=100):
    p = deepcopy(base)
    p.update({"slice_id": cid, "datasource": f"{ds}__table", "viz_type": tipo,
              "granularity_sqla": "data", "time_range": HISTORICO if tipo == SUAVE else "No filter",
              "color_scheme": "explodata", "y_axis_format": fmt,
              "adhoc_filters": filtro_metrica(metrica), "extra_form_data": {}})
    if tipo == KPI:
        p["metric"], p["subheader"] = ms[0], subtitle
        p.pop("metrics", None)
    else:
        p.pop("metric", None)
        p.update({"metrics": ms, "groupby": [], "show_legend": len(ms) > 1})
        if tipo == SUAVE:
            p.update({"x_axis": "data", "time_grain_sqla": "P1M",
                      "x_axis_time_format": "%m/%Y", "show_value": False})
        else:
            p.update({"x_axis": axis, "stack": None, "row_limit": limite,
                      "order_desc": True, "show_value": True})
    return p


def layout(charts, titulo):
    p = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": titulo}},
    }
    for i,(linha,l,h) in enumerate([
        (charts[:4],3,18),(charts[4:8],3,18),(charts[8:10],6,65),(charts[10:12],6,62)
    ],1):
        rid = f"ROW-DISP-{i}"
        p["GRID_ID"]["children"].append(rid)
        p[rid] = {"id": rid,"type":"ROW","children":[],"parents":["ROOT_ID","GRID_ID"],
                  "meta":{"background":"BACKGROUND_TRANSPARENT"}}
        for c in linha:
            cid=f"CHART-{c.id}"
            assert cid not in p
            p[rid]["children"].append(cid)
            p[cid]={"id":cid,"type":"CHART","children":[],"parents":["ROOT_ID","GRID_ID",rid],
                    "meta":{"chartId":c.id,"sliceName":c.slice_name,"width":l,"height":h}}
    return p


def filtros(fonte, ds, ids, hist, modelo, equipamento):
    # Copia a estrutura real dos filtros homologados do Executivo.
    data = next(f for f in fonte if f["filterType"] == "filter_time")
    seletor = next(f for f in fonte if f["filterType"] == "filter_select")
    result = []
    for nome, modelo_f, coluna, exc in [
        ("Período",data,None,[hist]),("Unidade",seletor,"unidade",[]),
        ("Modelo",seletor,modelo,[]),("Equipamento",seletor,equipamento,[])
    ]:
        f = deepcopy(modelo_f)
        f.update({"id":"NATIVE_FILTER-"+uuid4().hex,"name":nome,"cascadeParentIds":[],
                  "scope":{"rootPath":["ROOT_ID"],"excluded":exc},
                  "chartsInScope":[i for i in ids if i not in exc],"tabsInScope":[]})
        if coluna is None:
            f["defaultDataMask"]={"extraFormData":{"time_range":PERIODO},
                                  "filterState":{"value":PERIODO},"ownState":{}}
        else:
            f["targets"]=[{"datasetId":ds,"column":{"name":coluna}}]
            f["defaultDataMask"]={"extraFormData":{},"filterState":{},"ownState":{}}
        result.append(f)
    # Modelos disponíveis na unidade e equipamentos disponíveis no modelo.
    result[2]["cascadeParentIds"]=[result[1]["id"]]
    result[3]["cascadeParentIds"]=[result[1]["id"],result[2]["id"]]
    return result


def configurar_superset():
    """Reutiliza filtros e identidade do Executivo; não edita outros painéis."""
    from superset.app import create_app
    app=create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
        from superset.connectors.sqla.models import SqlaTable,SqlMetric

        banco=db.session.query(Database).filter_by(database_name=BANCO).one()
        old_ds=db.session.query(SqlaTable).filter_by(database_id=banco.id,
            schema="analytics",table_name="vw_disponibilidade").one()
        fonte=db.session.query(Dashboard).filter_by(slug=EXEC).one()
        painel=db.session.query(Dashboard).filter_by(slug=SLUG).one()
        antigos=list(painel.slices)
        ds=db.session.query(SqlaTable).filter_by(database_id=banco.id,
            schema="analytics",table_name=VIEW).one_or_none()
        permitidos={old_ds.id, ds.id if ds else None}
        exigir(antigos and all(c.datasource_type=="table" and c.datasource_id in permitidos
                              for c in antigos),"Painel 05 não está no dataset esperado.")
        fonte_filtros=json.loads(fonte.json_metadata or "{}").get("native_filter_configuration") or []
        exigir(any(f.get("filterType")=="filter_time" for f in fonte_filtros)
               and any(f.get("filterType")=="filter_select" for f in fonte_filtros),
               "Filtros do Executivo não encontrados.")
        # Salva metadados para recuperação antes de tocar no painel.
        path=Path("/tmp")/("frota_jornada_backup_"+datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")+".json")
        path.write_text(dumps({"dashboard_id":painel.id,"position_json":painel.position_json,
            "json_metadata":painel.json_metadata,"css":painel.css,
            "charts":[{"id":c.id,"slice_name":c.slice_name,"viz_type":c.viz_type,
                      "datasource_id":c.datasource_id,"params":c.params,
                      "query_context":getattr(c,"query_context",None)} for c in antigos]}),encoding="utf-8")
        print("BACKUP:",path,flush=True)
        # Novas visualizações usam a mesma configuração já aprovada.
        bases={KPI:params(next(c for c in antigos if c.viz_type==KPI)),
               SUAVE:params(next(c for c in antigos if c.viz_type in (SUAVE,"echarts_timeseries_line"))),
               BAR:params(next(c for c in antigos if c.viz_type==BAR))}
        try:
            if ds is None:
                ds=SqlaTable(table_name=VIEW,schema="analytics",database=banco)
                db.session.add(ds); db.session.flush()
            ds.fetch_metadata()
            ds.main_dttm_col="data"
            exigir(set(COLS)<={c.column_name for c in ds.columns},"Dataset incompleto.")
            metrics={m.metric_name:m for m in ds.metrics}
            for name,(expr,label) in EXPRESSOES.items():
                m=metrics.get(name)
                if m is None:
                    m=SqlMetric(table_id=ds.id,metric_name=name,expression=expr,verbose_name=label)
                    db.session.add(m);metrics[name]=m
                else:
                    m.expression=expr;m.verbose_name=label
            db.session.flush()
            charts=[];usados=set()
            def montar(title,tipo,ms,fmt,subtitle="",axis=None,metrica=None,limite=100):
                # Não modifica gráficos antigos: cria novos apenas no painel 05.
                # Em nova execução, reutiliza somente os próprios gráficos gerenciais.
                c=next((x for x in antigos if x.id not in usados and x.datasource_id==ds.id
                        and x.slice_name==title and not any(d.id!=painel.id for d in x.dashboards)),None)
                if c is None:
                    c=Slice(slice_name=title,viz_type=tipo,datasource_type="table",
                            datasource_id=ds.id,datasource_name=ds.table_name,params="{}")
                    c.owners=list(painel.owners);db.session.add(c);db.session.flush()
                c.slice_name,c.viz_type=title,tipo
                q=form(bases[tipo],c.id,ds.id,tipo,ms,fmt,subtitle,axis,metrica,limite)
                if tipo==BAR:
                    q["x_axis_sort"]=ms[0]
                    q["x_axis_sort_asc"]=False
                c.params=dumps(q)
                if hasattr(c,"query_context"): c.query_context=None
                usados.add(c.id);charts.append(c)
                return c

            for title,m,fmt,subtitle in KPIS: montar(title,KPI,[m],fmt,subtitle)
            hist=montar("Disponibilidade e utilização | cenário mensal (%)",SUAVE,
                        ["disponibilidade_pct","utilizacao_pct"],",.1f")
            # A série de manutenção mostra a substituição gradual da corretiva
            # pela preventiva, em percentual da jornada. Mantém histórico completo.
            manut=montar("Corretiva e preventiva | cenário mensal (% da jornada)",SUAVE,
                         ["corretiva_pct","preventiva_pct"],",.1f")
            montar("Maior corretiva por equipamento | até 10 (h)",BAR,
                   ["horas_corretiva"],",.1f",axis="equipamento",metrica="corretiva",limite=10)
            montar("Reserva e espera operacional por unidade (h)",BAR,
                   ["horas_reserva","horas_espera"],",.1f",axis="unidade")
            ids=[c.id for c in charts]
            exigir(len(ids)==12 and len(set(ids))==12,"Layout inválido.")
            meta=json.loads(painel.json_metadata or "{}")
            cores={}
            for name,cor in [
                ("disponibilidade_pct","#555555"),("utilizacao_pct","#E9BD38"),
                ("corretiva_pct","#B89428"),("preventiva_pct","#555555"),
                ("horas_corretiva","#E9BD38"),("horas_reserva","#555555"),
                ("horas_espera","#E9BD38")]:
                cores[name]=cor;cores[EXPRESSOES[name][1]]=cor
            meta.update({"color_scheme":"explodata","label_colors":cores,
                         "shared_label_colors":cores,"chart_configuration":{}})
            painel.position_json=dumps(layout(charts,painel.dashboard_title))
            painel.json_metadata=dumps(meta);painel.slices=charts;db.session.flush()
            fs=filtros(fonte_filtros,ds.id,ids,hist.id,"modelo","equipamento")
            # Ambos os históricos permanecem completos ao filtrar o período.
            fs[0]["scope"]["excluded"]=[hist.id,manut.id]
            fs[0]["chartsInScope"]=[i for i in ids if i not in (hist.id,manut.id)]
            meta=json.loads(painel.json_metadata or "{}")
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta)
            painel.description=("DEMONSTRAÇÃO SINTÉTICA. Cenário de manutenção reativa em 2025 "
                "e adoção gradual simulada do controle ExploData a partir de jan/2026. "
                "Horas trabalhadas e programadas preservadas. Corretiva adicional, preventiva, "
                "reserva e espera são hipóteses alocadas exclusivamente nas folgas originais; "
                "não representam resultados de clientes nem disponibilidade da britagem.")
            pid=painel.id;slug=painel.slug
            db.session.commit()
        except Exception:
            db.session.rollback();raise
        # Confere persistência dos filtros após a nova associação.
        db.session.expire_all()
        painel=db.session.query(Dashboard).filter_by(id=pid).one()
        meta=json.loads(painel.json_metadata or "{}")
        if len(meta.get("native_filter_configuration") or [])!=4:
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta);db.session.commit();db.session.expire_all()
            painel=db.session.query(Dashboard).filter_by(id=pid).one()
        exigir(len(json.loads(painel.json_metadata or "{}").get("native_filter_configuration",[]))==4,
               "Filtros não persistidos.")
        exigir({c.id for c in painel.slices}==set(ids),"Gráficos não persistidos.")
        print("PAINEL 05: 8 indicadores, 4 gráficos, 4 filtros. Cenário sintético.")
        print("Dashboard: /superset/dashboard/"+slug+"/")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--test",action="store_true",help="Valida a simulação sem banco")
    p.add_argument("--dados",type=Path,default=Path(__file__).resolve().parent/"dados")
    p.add_argument("--superset",action="store_true",help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.superset: configurar_superset();return
    rows=gerar(args.dados)
    if args.test: return
    # Confirma o container BI antes de carregar a nova fato no PostgreSQL.
    info=json.loads(executar("docker","inspect",BI))[0]
    exigir(info["State"]["Running"],"Superset demonstrativo não está ativo.")
    carregar(rows)
    # Arquivo de auditoria separado de demo/dados; o Gold loader não o importará.
    destino=args.dados.parent/"jornada_gerencial.csv"
    with destino.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=COLS);w.writeheader();w.writerows(rows)
    print("Auditoria gerencial:",destino)
    target="/tmp/corrigir_disponibilidade.py"
    subprocess.run(["docker","cp",str(Path(__file__).resolve()),f"{BI}:{target}"],check=True)
    subprocess.run(["docker","exec",BI,"python",target,"--superset"],check=True)
    print("CONCLUÍDO: outros dados e painéis preservados.")

if __name__=="__main__":
    main()
