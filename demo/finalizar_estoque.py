# -*- coding: utf-8 -*-
"""Frota Pró | Painel 04 — Estoque e movimentações, exclusivamente demo.

Saldo é uma fotografia: os indicadores de posição usam SOMENTE 28/12/2026.
Compras, consumo e transferências são fluxos: agregam o intervalo escolhido.
Não somar saldos diários. Não tratar transferências como consumo.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json,sys

BANCO="Frota Pro Demo"
EXEC="frota-pro-executivo"
SLUG="frota-pro-estoque"
KPI="big_number_total"
LINE="echarts_timeseries_line"
BAR="echarts_timeseries_bar"
PERIODO="2026-12-01 : 2026-12-29"
FECHAMENTO="2026-12-28 : 2026-12-29"
# A data final é exclusiva. A base sintética fecha em 28/12/2026.
POSICAO=[
    ("Saldo de combustível (L)","saldo_litros",",.0f"),
    ("Valor do estoque (PEPS)","saldo_valor","$,.2f"),
    ("Capacidade total (L)","capacidade_estoque_demo",",.0f"),
    ("Ocupação dos tanques (%)","ocupacao_pct",",.1f"),
]
FLUXOS=[
    ("Compras no período (L)","volume_comprado",",.0f"),
    ("Consumo no período (L)","volume_consumido",",.0f"),
    ("Transferências internas (L)","volume_transferido",",.0f"),
    ("Valor das compras (R$)","valor_compras","$,.2f"),
]

def dumps(o):return json.dumps(o,ensure_ascii=False)

def form(base,cid,ds,tipo,metricas,fmt,*,fixo=False,axis=None,subtitle="",vertical=False):
    p=deepcopy(base)
    p.update({"slice_id":cid,"datasource":f"{ds}__table","viz_type":tipo,
              "granularity_sqla":"data","time_range":FECHAMENTO if fixo else "No filter",
              "color_scheme":"explodata","y_axis_format":fmt,"adhoc_filters":[],
              "extra_form_data":{}})
    if tipo==KPI:
        p["metric"]=metricas[0];p["subheader"]=subtitle;p.pop("metrics",None)
    else:
        p.pop("metric",None)
        p.update({"metrics":metricas,"groupby":[],"show_legend":len(metricas)>1})
        if tipo==LINE:
            # Série de fechamentos diários: cada ponto representa uma posição,
            # sem média móvel e sem transformar saldo em fluxo mensal.
            p.update({"x_axis":"data","time_grain_sqla":"P1D",
                      "x_axis_time_format":"%d/%m","show_value":False})
        else:
            p.update({"x_axis":axis,"show_value":True,"stack":None,"row_limit":100})
            if vertical:
                p.update({"orientation":"vertical","time_grain_sqla":"P1D",
                          "x_axis_time_format":"%d/%m","show_value":False})
    return p

def layout(charts,titulo):
    p={"DASHBOARD_VERSION_KEY":"v2",
       "ROOT_ID":{"id":"ROOT_ID","type":"ROOT","children":["GRID_ID"]},
       "GRID_ID":{"id":"GRID_ID","type":"GRID","children":[],"parents":["ROOT_ID"]},
       "HEADER_ID":{"id":"HEADER_ID","type":"HEADER","meta":{"text":titulo}}}
    planos=[(charts[:4],3,18),(charts[4:8],3,18),(charts[8:10],6,72),(charts[10:12],6,64)]
    for i,(linha,w,h) in enumerate(planos,1):
        rid=f"ROW-EST-{i}";p["GRID_ID"]["children"].append(rid)
        p[rid]={"id":rid,"type":"ROW","children":[],"parents":["ROOT_ID","GRID_ID"],
                "meta":{"background":"BACKGROUND_TRANSPARENT"}}
        for c in linha:
            cid=f"CHART-{c.id}";assert cid not in p
            p[rid]["children"].append(cid)
            p[cid]={"id":cid,"type":"CHART","children":[],"parents":["ROOT_ID","GRID_ID",rid],
                    "meta":{"chartId":c.id,"sliceName":c.slice_name,"width":w,"height":h}}
    return p

def filtros(modelos,ds,ids,posicao,sem_unidade):
    data=deepcopy(next(f for f in modelos if f["filterType"]=="filter_time"))
    un=deepcopy(next(f for f in modelos if f["filterType"]=="filter_select"))
    for f,nome,exc in [(data,"Período das movimentações",posicao),(un,"Unidade",sem_unidade)]:
        f.update({"id":"NATIVE_FILTER-"+uuid4().hex,"name":nome,"cascadeParentIds":[],
                  "scope":{"rootPath":["ROOT_ID"],"excluded":exc},
                  "chartsInScope":[i for i in ids if i not in exc],"tabsInScope":[]})
    data["defaultDataMask"]={"extraFormData":{"time_range":PERIODO},
                             "filterState":{"value":PERIODO},"ownState":{}}
    un["targets"]=[{"datasetId":ds,"column":{"name":"unidade"}}]
    un["defaultDataMask"]={"extraFormData":{},"filterState":{},"ownState":{}}
    return [data,un]

def main():
    from superset.app import create_app
    app=create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
        from superset.connectors.sqla.models import SqlaTable,SqlMetric

        banco=db.session.query(Database).filter_by(database_name=BANCO).one()
        def dataset(name):
            return db.session.query(SqlaTable).filter_by(
                database_id=banco.id,schema="analytics",table_name=name).one()
        estoque=dataset("vw_estoque");mov=dataset("vw_movimentacoes");execds=dataset("vw_executivo")
        exec_=db.session.query(Dashboard).filter_by(slug=EXEC).one()
        painel=db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if painel is None:
            ps=[p for p in db.session.query(Dashboard).all()
                if (p.dashboard_title or "").casefold()=="frota pro | 04 - estoque"]
            if len(ps)!=1:raise RuntimeError("Painel 04 não encontrado.")
            painel=ps[0]
        anteriores=list(painel.slices)
        if not anteriores or any(c.datasource_type!="table" or c.datasource_id not in (estoque.id,mov.id)
                                  for c in anteriores):
            raise RuntimeError("O painel 04 não usa exclusivamente os datasets demo de estoque/movimento.")
        if any(c.datasource_id!=execds.id or c.datasource_type!="table" for c in exec_.slices):
            raise RuntimeError("Painel Executivo não é o modelo demo.")
        col_est={c.column_name for c in estoque.columns}
        col_mov={c.column_name for c in mov.columns}
        obrig={"data","unidade","saldo_litros","saldo_valor","capacidade_litros"}
        if not obrig<=col_est:raise RuntimeError(f"Colunas faltantes no estoque: {obrig-col_est}; {sorted(col_est)}")
        if not {"data","tipo","litros","valor"}<=col_mov:raise RuntimeError(f"Colunas de movimento: {sorted(col_mov)}")
        for ds in (estoque,mov):
            if not any(c.column_name=="data" and c.is_dttm for c in ds.columns):
                raise RuntimeError(f"Data não temporal em {ds.table_name}")
        local=next((n for n in ("tanque","local_estoque","local","local_id","local_estoque_id",
                    "tanque_id","codigo_local","codigo_local_estoque","codigo_tanque","local_codigo",
                    "id_local","nome_local","local_nome") if n in col_est),None)
        if not local:raise RuntimeError(f"Identificador do tanque não encontrado: {sorted(col_est)}")
        mov_unidade="unidade" in col_mov
        print("Identificador de estoque:",local,"| Movimentos possuem unidade:",mov_unidade)
        metas_exec=json.loads(exec_.json_metadata or "{}")
        modelos=metas_exec.get("native_filter_configuration") or []
        if len(modelos)<2:raise RuntimeError("Filtros aprovados do Executivo não encontrados.")
        def p(c):return json.loads(c.params or "{}")
        bases={KPI:p(next(c for c in exec_.slices if c.viz_type==KPI)),
               LINE:p(next(c for c in exec_.slices if c.viz_type in (LINE,"echarts_timeseries_smooth"))),
               BAR:p(next(c for c in exec_.slices if c.viz_type==BAR))}
        caminho=Path("/tmp")/("frota_estoque_backup_"+datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")+".json")
        caminho.write_text(dumps({"dashboard_id":painel.id,"position_json":painel.position_json,
            "json_metadata":painel.json_metadata,"css":painel.css,
            "charts":[{"id":c.id,"nome":c.slice_name,"viz_type":c.viz_type,"params":c.params,
                       "query_context":getattr(c,"query_context",None)} for c in anteriores]}),encoding="utf-8")
        print("BACKUP:",caminho,flush=True)
        try:
            met_est={m.metric_name:m for m in estoque.metrics}
            met_mov={m.metric_name:m for m in mov.metrics}
            req_est={m for _,m,_ in POSICAO}-{"capacidade_estoque_demo"}
            req_mov={m for _,m,_ in FLUXOS}
            if not req_est<=met_est.keys() or not req_mov<=met_mov.keys():
                raise RuntimeError(f"Métricas faltantes estoque {req_est-met_est.keys()}; movimentos {req_mov-met_mov.keys()}")
            cap=met_est.get("capacidade_estoque_demo")
            expr="SUM(capacidade_litros)"
            if cap is None:
                cap=SqlMetric(table_id=estoque.id,metric_name="capacidade_estoque_demo",
                              expression=expr,verbose_name="Capacidade dos locais")
                db.session.add(cap);met_est[cap.metric_name]=cap
            elif cap.expression.strip()!=expr:raise RuntimeError("Métrica de capacidade divergente")
            db.session.flush()
            charts=[];fixos=[];sem_unidade=[];usados=set()
            def montar(titulo,ds,tipo,ms,fmt,fixo=False,axis=None,subtitle="",vertical=False):
                cs=[c for c in anteriores if c.id not in usados and c.datasource_id==ds.id
                    and (c.viz_type==tipo or tipo==LINE and c.viz_type=="echarts_timeseries_smooth")
                    and not any(d.id!=painel.id for d in c.dashboards)]
                cs.sort(key=lambda c:c.slice_name!=titulo)
                if cs:c=cs[0]
                else:
                    c=Slice(slice_name=titulo,viz_type=tipo,datasource_type="table",
                            datasource_id=ds.id,datasource_name=ds.table_name,params="{}")
                    c.owners=list(painel.owners);db.session.add(c);db.session.flush()
                c.slice_name=titulo;c.viz_type=tipo
                c.params=dumps(form(bases[tipo],c.id,ds.id,tipo,ms,fmt,fixo=fixo,axis=axis,
                                    subtitle=subtitle,vertical=vertical))
                if hasattr(c,"query_context"):c.query_context=None
                usados.add(c.id);charts.append(c)
                if fixo:fixos.append(c.id)
                if ds.id==mov.id and not mov_unidade:sem_unidade.append(c.id)
                return c
            for t,m,fmt in POSICAO:
                montar(t,estoque,KPI,[m],fmt,fixo=True,subtitle="Posição em 28/12/2026")
            sufixo="" if mov_unidade else " | grupo"
            for t,m,fmt in FLUXOS:
                montar(t+sufixo,mov,KPI,[m],fmt,subtitle="Fluxo selecionado; não é saldo")
            montar("Saldo e capacidade por tanque | 28/12/2026 (L)",estoque,BAR,
                   ["saldo_litros","capacidade_estoque_demo"],",.0f",fixo=True,axis=local)
            montar("Ocupação por tanque | 28/12/2026 (%)",estoque,BAR,
                   ["ocupacao_pct"],",.1f",fixo=True,axis=local)
            montar("Estoque | fechamento diário (L)",estoque,LINE,["saldo_litros"],",.0f")
            montar("Compras e consumo por dia (L)"+sufixo,mov,BAR,
                   ["volume_comprado","volume_consumido"],",.0f",axis="data",vertical=True)
            ids=[c.id for c in charts]
            assert len(ids)==12 and len(set(ids))==12
            meta=json.loads(painel.json_metadata or "{}");cores={}
            for ms,name,cor in [
                (met_est,"saldo_litros","#E9BD38"),(met_est,"capacidade_estoque_demo","#555555"),
                (met_est,"ocupacao_pct","#E9BD38"),
                (met_mov,"volume_comprado","#555555"),(met_mov,"volume_consumido","#E9BD38")]:
                cores[name]=cor
                if ms[name].verbose_name:cores[ms[name].verbose_name]=cor
            meta.update({"color_scheme":"explodata","label_colors":cores,"shared_label_colors":cores,
                         "chart_configuration":{}})
            painel.position_json=dumps(layout(charts,painel.dashboard_title))
            painel.json_metadata=dumps(meta);painel.slices=charts
            db.session.flush()
            # Primeiro as associações, depois os filtros: evita a limpeza automática.
            fs=filtros(modelos,estoque.id,ids,fixos,sem_unidade)
            meta=json.loads(painel.json_metadata or "{}")
            meta["native_filter_configuration"]=fs;painel.json_metadata=dumps(meta)
            pid=painel.id;slug=painel.slug;db.session.commit()
        except Exception:
            db.session.rollback();raise
        db.session.expire_all()
        painel=db.session.query(Dashboard).filter_by(id=pid).one()
        meta=json.loads(painel.json_metadata or "{}")
        if len(meta.get("native_filter_configuration") or [])!=2:
            meta["native_filter_configuration"]=fs;painel.json_metadata=dumps(meta)
            db.session.commit();db.session.expire_all()
            painel=db.session.query(Dashboard).filter_by(id=pid).one()
        assert len(json.loads(painel.json_metadata or "{}").get("native_filter_configuration") or [])==2
        print("PAINEL 04: 8 indicadores, 4 gráficos, 2 filtros persistidos.")
        print("Posição de estoque: 28/12/2026; fluxo e histórico: período selecionado.")
        if not mov_unidade:print("Atenção: os gráficos de fluxo são do grupo; a view não possui unidade.")
        print("Dashboard: /superset/dashboard/"+slug+"/")

def testar():
    from types import SimpleNamespace as NS
    ids=list(range(1,13));cs=[NS(id=i,slice_name=str(i)) for i in ids]
    lay=layout(cs,"Teste")
    assert all(sum(lay[c]["meta"]["width"] for c in lay[row]["children"])==12
        for row in lay["GRID_ID"]["children"])
    f=filtros([{"filterType":"filter_time"},{"filterType":"filter_select"}],3,ids,[1,2,3,4,9,10],[])
    assert f[0]["scope"]["excluded"]==[1,2,3,4,9,10]
    assert form({},1,3,KPI,["saldo_litros"],",.0f",fixo=True)["time_range"]==FECHAMENTO
    assert form({},1,3,KPI,["volume_comprado"],",.0f")["time_range"]=="No filter"
    print("OK: layout e separação entre estoque e fluxo.")

if __name__=="__main__":
    if "--test" in sys.argv:testar()
    else:main()
