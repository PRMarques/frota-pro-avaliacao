# -*- coding: utf-8 -*-
"""Frota Pró | Painel 03 — Eficiência da frota, exclusivamente demo.

L/h e km/L são separados por unidade de medição. Os indicadores são calculados
sobre somas, e o custo excedente é uma estimativa frente à referência simulada.
Nenhuma tabela operacional, dado do CTASmart ou outro dashboard é alterado.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json
import sys

BANCO = "Frota Pro Demo"
EXEC = "frota-pro-executivo"
SLUG = "frota-pro-eficiencia"
SUAVE = "echarts_timeseries_smooth"
BAR = "echarts_timeseries_bar"
KPI = "big_number_total"
PERIODO = "2026-12-01 : 2026-12-29"
HISTORICO = "2025-01-01 : 2026-12-29"

# Para equipamentos com horímetro, menor L/h é melhor.
# Para veículos com odômetro, maior km/L é melhor.
# A referência de uma operação sem consumo direto não vira um falso índice zero.
NOVAS = {
    "lh_ref_ef": (
        "SUM(litros_referencia) FILTER (WHERE metrica = 'h') / "
        "NULLIF(SUM(horas_trabalhadas) FILTER (WHERE metrica = 'h'), 0)",
        "Referência L/h"),
    "kml_ref_ef": (
        "SUM(km) FILTER (WHERE metrica = 'km') / "
        "NULLIF(SUM(litros_referencia) FILTER (WHERE metrica = 'km'), 0)",
        "Referência km/L"),
    "ocorrencias_criticas_ef": (
        "COUNT(*) FILTER (WHERE status_consumo = 'CRITICO')",
        "Registros críticos"),
}
KPIS = [
    ("Consumo realizado (L)", "consumo_real", ",.0f", ""),
    ("Consumo de referência (L)", "consumo_referencia", ",.0f", "Referência simulada"),
    ("Desvio líquido (L)", "desvio_litros", "+,.0f", "Real − referência"),
    ("Desvio líquido (%)", "desvio_pct", "+,.2f", ""),
    ("Custo excedente estimado", "custo_excedente", "$,.2f", "Frente à referência simulada"),
    ("Registros em condição crítica", "ocorrencias_criticas_ef", ",.0f", "Não equivale a equipamentos distintos"),
]


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False)


def params(c):
    return json.loads(c.params or "{}")


def filtro_metrica(metrica):
    """Filtro SQL estruturado para não misturar horímetros e odômetros."""
    return [{"expressionType": "SIMPLE", "clause": "WHERE", "subject": "metrica",
             "operator": "IN", "operatorId": "IN", "comparator": [metrica],
             "filterOptionName": f"filter-eficiencia-{metrica}"}] if metrica else []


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
        (charts[:3],4,18),(charts[3:6],4,18),(charts[6:8],6,65),(charts[8:10],6,62)
    ],1):
        rid = f"ROW-EF-{i}"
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
        ds=db.session.query(SqlaTable).filter_by(
            database_id=banco.id,schema="analytics",table_name="vw_eficiencia").one()
        fonte=db.session.query(Dashboard).filter_by(slug=EXEC).one()
        painel=db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if painel is None:
            candidatos=[d for d in db.session.query(Dashboard).all()
                        if (d.dashboard_title or "").casefold() in (
                            "frota pro | 03 - eficiencia","frota pro | 03 - eficiência")]
            if len(candidatos)!=1:
                raise RuntimeError("Painel 03 não encontrado inequivocamente.")
            painel=candidatos[0]
        antigos=list(painel.slices)
        if not antigos or any(c.datasource_type!="table" or c.datasource_id!=ds.id for c in antigos):
            raise RuntimeError("Painel 03 não usa exclusivamente vw_eficiencia do demo.")
        execds=db.session.query(SqlaTable).filter_by(
            database_id=banco.id,schema="analytics",table_name="vw_executivo").one()
        if not fonte.slices or any(c.datasource_type!="table" or c.datasource_id!=execds.id
                                   for c in fonte.slices):
            raise RuntimeError("Painel de referência não está no demo.")

        cols={c.column_name for c in ds.columns}
        obrig={"data","unidade","metrica","litros","litros_referencia",
                "horas_trabalhadas","km","status_consumo"}
        if not obrig<=cols:
            raise RuntimeError(f"Colunas faltantes: {obrig-cols}; disponíveis: {sorted(cols)}")
        if not any(c.column_name=="data" and c.is_dttm for c in ds.columns):
            raise RuntimeError("Coluna data não reconhecida como temporal.")
        modelo=next((x for x in ("modelo","modelo_equipamento","equipamento_modelo") if x in cols),None)
        equipamento=next((x for x in ("equipamento","equipamento_id","codigo_equipamento","id_equipamento") if x in cols),None)
        if not modelo or not equipamento:
            raise RuntimeError(f"Colunas modelo/equipamento não encontradas: {sorted(cols)}")
        print("Dimensões:",modelo,equipamento)

        bases={KPI:params(next(c for c in fonte.slices if c.viz_type==KPI)),
               SUAVE:params(next(c for c in fonte.slices if c.viz_type in (SUAVE,"echarts_timeseries_line"))),
               BAR:params(next(c for c in fonte.slices if c.viz_type==BAR))}
        fonte_meta=json.loads(fonte.json_metadata or "{}")
        fonte_filtros=fonte_meta.get("native_filter_configuration") or []
        if not any(f.get("filterType")=="filter_time" for f in fonte_filtros) or not any(
            f.get("filterType")=="filter_select" for f in fonte_filtros):
            raise RuntimeError("Filtros do Executivo não encontrados.")
        path=Path("/tmp")/("frota_eficiencia_backup_"+datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")+".json")
        path.write_text(dumps({"dashboard_id":painel.id,"position_json":painel.position_json,
            "json_metadata":painel.json_metadata,"css":painel.css,
            "charts":[{"id":c.id,"slice_name":c.slice_name,"viz_type":c.viz_type,
                       "params":c.params,"query_context":getattr(c,"query_context",None)}
                      for c in antigos]}),encoding="utf-8")
        print("BACKUP:",path,flush=True)

        try:
            metrics={m.metric_name:m for m in ds.metrics}
            required=({m for _,m,_,_ in KPIS}-set(NOVAS))|{"litros_hora","km_litro"}
            if not required<=metrics.keys():
                raise RuntimeError(f"Métricas ausentes: {required-metrics.keys()}")
            for name,(expr,label) in NOVAS.items():
                m=metrics.get(name)
                if m is None:
                    m=SqlMetric(table_id=ds.id,metric_name=name,expression=expr,verbose_name=label)
                    db.session.add(m);metrics[name]=m
                elif m.expression.strip()!=expr:
                    raise RuntimeError(f"Métrica existente com expressão diferente: {name}")
            db.session.flush()

            charts=[];usados=set()
            def montar(title,tipo,ms,fmt,subtitle="",axis=None,metrica=None,limite=100):
                candidatos=[c for c in antigos if c.id not in usados
                    and (c.viz_type==tipo or tipo==SUAVE and c.viz_type=="echarts_timeseries_line")
                    and not any(d.id!=painel.id for d in c.dashboards)]
                candidatos.sort(key=lambda c:c.slice_name!=title)
                if candidatos:c=candidatos[0]
                else:
                    c=Slice(slice_name=title,viz_type=tipo,datasource_type="table",
                        datasource_id=ds.id,datasource_name=ds.table_name,params="{}")
                    c.owners=list(painel.owners)
                    db.session.add(c);db.session.flush()
                c.slice_name,c.viz_type=title,tipo
                c.params=dumps(form(bases[tipo],c.id,ds.id,tipo,ms,fmt,subtitle,axis,metrica,limite))
                if hasattr(c,"query_context"):c.query_context=None
                usados.add(c.id);charts.append(c)
                return c

            for title,m,fmt,subtitle in KPIS:
                montar(title,KPI,[m],fmt,subtitle)
            hist=montar("Desvio de consumo | histórico mensal (%)",SUAVE,["desvio_pct"],"+,.1f")
            montar("Custo excedente estimado por equipamento | até 10",BAR,
                   ["custo_excedente"],"$,.0f",axis=equipamento,limite=10)
            montar("Equipamentos por modelo | consumo real e referência (L/h)",BAR,
                   ["litros_hora","lh_ref_ef"],",.1f",axis=modelo,metrica="h")
            montar("Veículos por modelo | eficiência real e referência (km/L)",BAR,
                   ["km_litro","kml_ref_ef"],",.2f",axis=modelo,metrica="km")

            ids=[c.id for c in charts]
            assert len(ids)==10 and len(set(ids))==10
            meta=json.loads(painel.json_metadata or "{}")
            cores={}
            for name,cor in [("litros_hora","#E9BD38"),("lh_ref_ef","#555555"),
                ("km_litro","#E9BD38"),("kml_ref_ef","#555555"),
                ("desvio_pct","#E9BD38"),("custo_excedente","#E9BD38")]:
                cores[name]=cor
                if metrics[name].verbose_name:cores[metrics[name].verbose_name]=cor
            meta.update({"color_scheme":"explodata","label_colors":cores,
                         "shared_label_colors":cores,"chart_configuration":{}})
            # Importante: gravar primeiro as associações dos charts.
            # O Superset pode remover filtros antigos ao modificar as associações.
            painel.position_json=dumps(layout(charts,painel.dashboard_title))
            painel.json_metadata=dumps(meta)
            painel.slices=charts
            db.session.flush()
            # Criar os filtros depois das associações, não antes.
            fs=filtros(fonte_filtros,ds.id,ids,hist.id,modelo,equipamento)
            meta=json.loads(painel.json_metadata or "{}")
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta)
            pid=painel.id;slug=painel.slug
            db.session.commit()
        except Exception:
            db.session.rollback();raise

        # Validar a persistência após o commit; se houver limpeza automática
        # de filtros, regravar somente o metadado, sem mexer nas associações.
        db.session.expire_all()
        painel=db.session.query(Dashboard).filter_by(id=pid).one()
        meta=json.loads(painel.json_metadata or "{}")
        if len(meta.get("native_filter_configuration") or [])!=4:
            meta["native_filter_configuration"]=fs
            painel.json_metadata=dumps(meta);db.session.commit();db.session.expire_all()
            painel=db.session.query(Dashboard).filter_by(id=pid).one()
        fs_persistidos=json.loads(painel.json_metadata or "{}").get("native_filter_configuration") or []
        assert len(fs_persistidos)==4,"Filtros não persistidos."
        print("PAINEL 03: 6 indicadores, 4 gráficos; filtros persistidos:",
              [f["name"] for f in fs_persistidos])
        print("Dashboard: /superset/dashboard/"+slug+"/")


def testar():
    from types import SimpleNamespace as NS
    cs=[NS(id=i,slice_name=str(i)) for i in range(1,11)]
    p=layout(cs,"Teste")
    assert all(sum(p[c]["meta"]["width"] for c in p[row]["children"])==12
               for row in p["GRID_ID"]["children"])
    fs=filtros([{"filterType":"filter_time"},{"filterType":"filter_select"}],
               2,list(range(1,11)),7,"modelo","equipamento")
    assert len(fs)==4 and fs[0]["scope"]["excluded"]==[7]
    assert all(len(f["chartsInScope"])==10 for f in fs[1:])
    for tipo in ("h","km"):
        q=form({},1,2,BAR,["a","b"],",.1f",axis="modelo",metrica=tipo)
        assert q["adhoc_filters"][0]["comparator"]==[tipo]
    print("OK: layout, filtros, separação de métricas h/km.")


if __name__=="__main__":
    if "--test" in sys.argv:testar()
    else:main()
