# -*- coding: utf-8 -*-
"""Frota Pró | Painel 02 — Combustível (Superset demonstrativo).

Ajusta somente metadados de gráficos, filtros e dashboard.
Reutiliza estilos e parâmetros do Executivo já aprovados no navegador.
Não altera o painel Executivo, o Data Warehouse ou a integração de abastecimento.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

BANCO = "Frota Pro Demo"
VIEW = "vw_executivo"
SLUG = "frota-pro-combustivel"
EXEC = "frota-pro-executivo"
PERIODO = "2026-12-01 : 2026-12-29"
HISTORICO = "2025-01-01 : 2026-12-29"
SUAVE = "echarts_timeseries_smooth"
PALETA = "explodata"

# Razões são calculadas por soma dos numeradores e denominadores.
# Não usamos média de médias, nem multiplicamos percentuais novamente.
NOVAS_METRICAS = {
    "referencia_consumo_comb": ("SUM(referencia)", "Consumo previsto"),
    "desvio_consumo_pct_comb": (
        "100.0 * (SUM(litros) - SUM(referencia)) / NULLIF(SUM(referencia), 0)",
        "Desvio do consumo (%)"
    ),
}
KPIS = [
    ("Consumo realizado (L)", "consumo_total", ",.0f", ""),
    ("Consumo previsto (L)", "referencia_consumo_comb", ",.0f", "Referência simulada"),
    ("Desvio do consumo (L)", "desvio_consumo_exec", "+,.0f", "Realizado − previsto"),
    ("Custo do diesel (PEPS)", "custo_total", "$,.2f", ""),
    ("Consumo específico (L/t)", "litros_por_tonelada", ",.3f", ""),
    ("Custo de diesel por tonelada", "custo_por_tonelada", "$,.2f", ""),
]
LINHAS = [
    ("Consumo realizado e previsto | histórico mensal (L)",
     ["consumo_total", "referencia_consumo_comb"], ",.0f"),
    ("Consumo específico | histórico mensal (L/t)", ["litros_por_tonelada"], ",.3f"),
]
BARRAS = [
    ("Consumo específico por unidade (L/t)", ["litros_por_tonelada"], ",.3f"),
    ("Desvio do consumo por unidade (%)", ["desvio_consumo_pct_comb"], "+,.1f"),
]


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False)


def ler_params(c):
    p = json.loads(c.params or "{}")
    if not isinstance(p, dict):
        raise ValueError(f"Parâmetros inválidos: {c.id}")
    return p


def preparar_params(base, chart_id, dataset, tipo, metricas, formato, subtitle=""):
    """Parte do formulário já funcional e adapta somente a visualização."""
    p = deepcopy(base)
    p.update({"slice_id": chart_id, "datasource": f"{dataset}__table",
              "viz_type": tipo, "color_scheme": PALETA,
              "adhoc_filters": [], "extra_form_data": {},
              "granularity_sqla": "data", "y_axis_format": formato,
              "time_range": HISTORICO if tipo == SUAVE else "No filter"})
    if tipo == "big_number_total":
        p["metric"] = metricas[0]
        p["subheader"] = subtitle
        p.pop("metrics", None)
    else:
        p.pop("metric", None)
        p.update({"metrics": metricas, "groupby": []})
        if tipo == SUAVE:
            p.update({"x_axis": "data", "time_grain_sqla": "P1M",
                      "show_legend": len(metricas) > 1, "show_value": False,
                      "x_axis_time_format": "%m/%Y"})
        else:
            p.update({"x_axis": "unidade", "show_legend": False,
                      "show_value": True, "row_limit": 100})
    return p


def layout(charts, titulo):
    """Seis indicadores em duas linhas, quatro gráficos em duas linhas."""
    p = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": titulo}},
    }
    for idx, (linha, largura, altura) in enumerate([
        (charts[:3], 4, 18), (charts[3:6], 4, 18),
        (charts[6:8], 6, 50), (charts[8:10], 6, 50),
    ], 1):
        rid = f"ROW-COMB-{idx}"
        p["GRID_ID"]["children"].append(rid)
        p[rid] = {"id": rid, "type": "ROW", "children": [],
                  "parents": ["ROOT_ID", "GRID_ID"],
                  "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for c in linha:
            cid = f"CHART-{c.id}"
            assert cid not in p, "Gráfico duplicado"
            p[rid]["children"].append(cid)
            p[cid] = {"id": cid, "type": "CHART", "children": [],
                      "parents": ["ROOT_ID", "GRID_ID", rid],
                      "meta": {"chartId": c.id, "sliceName": c.slice_name,
                               "width": largura, "height": altura}}
    return p


def filtros(ds, ids, historicos):
    """Período restringe os indicadores e barras; unidade filtra tudo."""
    def f(nome, tipo, chave, targets, mask, exc, ctrl):
        return {"id": f"NATIVE_FILTER-comb-{chave}", "name": nome,
                "filterType": tipo, "type": "NATIVE_FILTER", "description": "",
                "targets": targets, "defaultDataMask": mask, "controlValues": ctrl,
                "cascadeParentIds": [], "scope": {"rootPath": ["ROOT_ID"], "excluded": exc},
                "chartsInScope": [i for i in ids if i not in exc], "tabsInScope": []}
    return [
        f("Período", "filter_time", "periodo", [{}],
          {"extraFormData": {"time_range": PERIODO},
           "filterState": {"value": PERIODO}, "ownState": {}}, historicos, {}),
        f("Unidade", "filter_select", "unidade", [{"datasetId": ds, "column": {"name": "unidade"}}],
          {"extraFormData": {}, "filterState": {}, "ownState": {}}, [],
          {"enableEmptyFilter": False, "defaultToFirstItem": False,
           "multiSelect": True, "searchAllOptions": False, "inverseSelection": False}),
    ]


def main():
    from superset.app import create_app
    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
        from superset.connectors.sqla.models import SqlaTable, SqlMetric

        banco = db.session.query(Database).filter_by(database_name=BANCO).one()
        ds = db.session.query(SqlaTable).filter_by(
            database_id=banco.id, schema="analytics", table_name=VIEW).one()
        executivo = db.session.query(Dashboard).filter_by(slug=EXEC).one()
        painel = db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        # Alternativa caso o slug antigo seja diferente: localizar pelo título exato.
        if painel is None:
            candidatos = [
                d for d in db.session.query(Dashboard).all()
                if (d.dashboard_title or "").casefold() in (
                    "frota pro | 02 - combustivel", "frota pro | 02 - combustível")
            ]
            if len(candidatos) != 1:
                raise RuntimeError("Painel 02 não localizado inequivocamente.")
            painel = candidatos[0]
        if painel.id == executivo.id:
            raise RuntimeError("Proteção do painel Executivo.")
        anteriores = list(painel.slices)
        if not anteriores or any(c.datasource_id != ds.id or c.datasource_type != "table"
                                  for c in anteriores + list(executivo.slices)):
            raise RuntimeError("O painel não utiliza exclusivamente o dataset demo esperado.")
        colunas = {c.column_name for c in ds.columns}
        necessarias = {"data", "unidade", "litros", "referencia", "custo", "toneladas"}
        if not necessarias <= colunas:
            raise RuntimeError(f"Colunas ausentes: {necessarias - colunas}")
        if not any(c.column_name == "data" and c.is_dttm for c in ds.columns):
            raise RuntimeError("A coluna data deve ser temporal.")
        # Aproveitar apenas modelos de gráficos já comprovados pelo Executivo.
        fontes = {
            "big_number_total": next(c for c in executivo.slices if c.viz_type == "big_number_total"),
            SUAVE: next(c for c in executivo.slices if c.viz_type in (SUAVE, "echarts_timeseries_line")),
            "echarts_timeseries_bar": next(c for c in executivo.slices if c.viz_type == "echarts_timeseries_bar"),
        }
        bases = {tipo: ler_params(c) for tipo, c in fontes.items()}
        backup = Path("/tmp") / ("frota_combustivel_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json")
        backup.write_text(dumps({
            "dashboard_id": painel.id, "slug": painel.slug,
            "position_json": painel.position_json, "json_metadata": painel.json_metadata,
            "css": painel.css,
            "charts": [{"id": c.id, "slice_name": c.slice_name, "viz_type": c.viz_type,
                        "params": c.params, "query_context": getattr(c, "query_context", None)}
                       for c in anteriores]
        }), encoding="utf-8")
        print(f"BACKUP: {backup}", flush=True)

        try:
            metrics = {m.metric_name: m for m in ds.metrics}
            requeridas = {m for _, m, _, _ in KPIS} - set(NOVAS_METRICAS)
            if not requeridas <= metrics.keys():
                raise RuntimeError(f"Métricas ausentes: {requeridas - metrics.keys()}")
            for nome, (expr, label) in NOVAS_METRICAS.items():
                m = metrics.get(nome)
                if m is None:
                    m = SqlMetric(table_id=ds.id, metric_name=nome)
                    m.expression, m.verbose_name = expr, label
                    db.session.add(m)
                    metrics[nome] = m
                elif m.expression.strip() != expr:
                    raise RuntimeError(f"Métrica divergente: {nome}")
            db.session.flush()

            usados = set()
            charts = []

            def montar(titulo, tipo, metricas, fmt, subtitle=""):
                # Reaproveitar charts somente se exclusivos do painel 02.
                def compativel(c):
                    return c.viz_type == tipo or (
                        tipo == SUAVE and c.viz_type == "echarts_timeseries_line")
                candid = [c for c in anteriores
                          if c.id not in usados and compativel(c)
                          and not any(d.id != painel.id for d in c.dashboards)]
                # Preferência por correspondência de título ou de métrica.
                def prioridade(c):
                    p = ler_params(c)
                    mesmo = p.get("metric") in metricas or any(
                        x in metricas for x in p.get("metrics", []))
                    return (c.slice_name != titulo, not mesmo)
                candid.sort(key=prioridade)
                c = candid[0] if candid else None
                if c is None:
                    c = Slice(slice_name=titulo, viz_type=tipo, datasource_type="table",
                              datasource_id=ds.id, datasource_name=ds.table_name, params="{}")
                    c.owners = list(painel.owners)
                    db.session.add(c)
                    db.session.flush()
                usados.add(c.id)
                c.slice_name, c.viz_type = titulo, tipo
                c.params = dumps(preparar_params(bases[tipo], c.id, ds.id, tipo,
                                                metricas, fmt, subtitle))
                if hasattr(c, "query_context"):
                    c.query_context = None
                charts.append(c)
                return c

            for titulo, metrica, fmt, subtitle in KPIS:
                montar(titulo, "big_number_total", [metrica], fmt, subtitle)
            hist_ids = [montar(t, SUAVE, ms, fmt).id for t, ms, fmt in LINHAS]
            for t, ms, fmt in BARRAS:
                montar(t, "echarts_timeseries_bar", ms, fmt)

            ids = [c.id for c in charts]
            meta = json.loads(painel.json_metadata or "{}")
            cores = {}
            for name, cor in [("consumo_total", "#E9BD38"),
                              ("referencia_consumo_comb", "#555555"),
                              ("litros_por_tonelada", "#E9BD38"),
                              ("desvio_consumo_pct_comb", "#E9BD38")]:
                cores[name] = cor
                if metrics[name].verbose_name:
                    cores[metrics[name].verbose_name] = cor
            meta.update({"color_scheme": PALETA, "label_colors": cores,
                         "shared_label_colors": cores,
                         "native_filter_configuration": filtros(ds.id, ids, hist_ids),
                         "chart_configuration": {}})
            painel.position_json = dumps(layout(charts, painel.dashboard_title))
            painel.json_metadata = dumps(meta)
            painel.slices = charts
            # Não modifica CSS, slug, proprietário ou status de publicação.
            db.session.flush()
            assert len(charts) == 10 and len(set(ids)) == 10
            db.session.commit()
            print("PAINEL 02 ATUALIZADO: 6 indicadores, 4 gráficos, 2 filtros.")
            print(f"Dashboard: /superset/dashboard/{painel.slug}/")
        except Exception:
            db.session.rollback()
            raise


def testar():
    from types import SimpleNamespace as NS
    charts = [NS(id=i, slice_name=str(i)) for i in range(1, 11)]
    p = layout(charts, "Teste")
    for row in p["GRID_ID"]["children"]:
        assert sum(p[c]["meta"]["width"] for c in p[row]["children"]) == 12
    fs = filtros(1, list(range(1, 11)), [7, 8])
    assert fs[0]["scope"]["excluded"] == [7, 8]
    assert len(fs[1]["chartsInScope"]) == 10
    for tipo, ms, fmt in [
        ("big_number_total", ["consumo_total"], ",.0f"),
        (SUAVE, ["consumo_total", "referencia_consumo_comb"], ",.0f"),
        ("echarts_timeseries_bar", ["litros_por_tonelada"], ",.3f"),
    ]:
        q = preparar_params({}, 1, 1, tipo, ms, fmt)
        assert q["color_scheme"] == PALETA and q["viz_type"] == tipo
        assert q["time_range"] == (HISTORICO if tipo == SUAVE else "No filter")
    print("OK: estrutura, parâmetros de gráficos e escopo de filtros.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        testar()
    else:
        main()
