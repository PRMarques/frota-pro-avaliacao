# -*- coding: utf-8 -*-
"""Frota Pró | Ajuste exclusivo do painel executivo demonstrativo.

Executar dentro de frota_pro_demo_bi, nunca no Superset operacional.
Não consulta APIs externas, arquivos operacionais ou tabelas do PostgreSQL.
As métricas são expressões de leitura, registradas no metadado do Superset.
O SQL do DW e os dados já validados permanecem intactos.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

SLUG = "frota-pro-executivo"
BANCO = "Frota Pro Demo"
DATASET = "vw_executivo"
# A base demonstrativa termina em 28/12/2026. O limite final é exclusivo.
PERIODO_PADRAO = "2026-12-01 : 2026-12-29"
HISTORICO = "2025-01-01 : 2026-12-29"
PALETA = "explodata"

# O fator 100 já está na expressão de atingimento_pct; não usar formato D3 %.
# Desvio é realizado menos referência/meta: sinal negativo = abaixo, positivo = acima.
NOVAS_METRICAS = {
    "desvio_producao_exec": (
        "SUM(toneladas) - SUM(meta_toneladas)", "Desvio da produção"
    ),
    "desvio_consumo_exec": (
        "SUM(litros) - SUM(referencia)", "Desvio de consumo"
    ),
}
# Chave: (título, métrica, formato D3). O título informa a unidade.
KPIS = [
    ("Meta de produção (t)", "meta_total", ",.0f"),
    ("Produção realizada (t)", "producao_total", ",.0f"),
    ("Atingimento da meta (%)", "atingimento_pct", ",.2f"),
    ("Desvio da produção (t)", "desvio_producao_exec", "+,.0f"),
    ("Consumo de diesel (L)", "consumo_total", ",.0f"),
    ("Custo de diesel", "custo_total", "$,.2f"),
    ("Custo de diesel por tonelada", "custo_por_tonelada", "$,.2f"),
    ("Desvio do consumo (L)", "desvio_consumo_exec", "+,.0f"),
]
BARRAS = [
    ("Atingimento por unidade (%)", "atingimento_pct", ",.1f"),
    ("Custo de diesel por tonelada | por unidade", "custo_por_tonelada", "$,.2f"),
    ("Desvio do consumo por unidade (L)", "desvio_consumo_exec", "+,.0f"),
]


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def params(chart):
    """Ler os parâmetros já funcionais no Superset, sem reinventar plugins."""
    value = json.loads(chart.params or "{}")
    if not isinstance(value, dict):
        raise RuntimeError(f"Parâmetros inválidos no chart {chart.id}")
    return value


def possui_metrica(chart, metrica):
    p = params(chart)
    return p.get("metric") == metrica or metrica in (p.get("metrics") or [])


def layout(charts, header):
    """Montar o grid nativo de 12 colunas; cada chart recebe posição única."""
    p = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": header}},
    }
    # Duas linhas de indicadores, seguidas por duas linhas de gráficos.
    planos = [
        (charts[0:4], 3, 18),
        (charts[4:8], 3, 18),
        (charts[8:10], 6, 50),
        (charts[10:12], 6, 50),
    ]
    for indice, (linha, largura, altura) in enumerate(planos, 1):
        rid = f"ROW-EXEC-{indice}"
        p["GRID_ID"]["children"].append(rid)
        p[rid] = {
            "id": rid, "type": "ROW", "children": [],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for chart in linha:
            cid = f"CHART-{chart.id}"
            if cid in p:
                raise RuntimeError(f"Chart duplicado no layout: {chart.id}")
            p[rid]["children"].append(cid)
            p[cid] = {
                "id": cid, "type": "CHART", "children": [],
                "parents": ["ROOT_ID", "GRID_ID", rid],
                "meta": {"chartId": chart.id, "sliceName": chart.slice_name,
                         "width": largura, "height": altura},
            }
    return p


def filtros(dataset_id, chart_ids, historico_id):
    """O período não restringe o histórico; a unidade filtra todos os charts."""
    def filtro(nome, tipo, id_filtro, targets, mask, excluidos, controls):
        return {
            "id": id_filtro, "name": nome, "filterType": tipo,
            "description": "", "type": "NATIVE_FILTER",
            "targets": targets, "defaultDataMask": mask,
            "controlValues": controls, "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": excluidos},
            "chartsInScope": [i for i in chart_ids if i not in excluidos],
            "tabsInScope": [],
        }
    return [
        filtro("Período", "filter_time", "NATIVE_FILTER-exec-periodo", [{}],
               {"extraFormData": {"time_range": PERIODO_PADRAO},
                "filterState": {"value": PERIODO_PADRAO}, "ownState": {}},
               [historico_id], {}),
        filtro("Unidade", "filter_select", "NATIVE_FILTER-exec-unidade",
               [{"datasetId": dataset_id, "column": {"name": "unidade"}}],
               {"extraFormData": {}, "filterState": {}, "ownState": {}},
               [], {"enableEmptyFilter": False, "defaultToFirstItem": False,
                    "multiSelect": True, "searchAllOptions": False,
                    "inverseSelection": False}),
    ]


def configurar_chart(chart, base, dataset_id, titulo, metrica=None, fmt=None,
                      historico=False, barra=False):
    """Reusar parâmetros de charts que já renderizam no ambiente."""
    p = deepcopy(base)
    p.update({
        "slice_id": chart.id,
        "datasource": f"{dataset_id}__table",
        "color_scheme": PALETA,
        "time_range": HISTORICO if historico else "No filter",
        "granularity_sqla": "data",
        # Filtros nativos vêm do dashboard, não de valores antigos do Explore.
        "adhoc_filters": [],
        "extra_form_data": {},
    })
    if metrica:
        if barra:
            p["metrics"] = [metrica]
            p["show_value"] = True
            p["show_legend"] = False
        else:
            p["metric"] = metrica
            p.pop("metrics", None)
            p["subheader"] = {
                "desvio_producao_exec": "Realizado − meta",
                "desvio_consumo_exec": "Real − referência simulada",
            }.get(metrica, "")
        p["y_axis_format"] = fmt
    if historico:
        p["metrics"] = ["producao_total", "meta_total"]
        p["show_legend"] = True
        p["show_value"] = False
        p["y_axis_format"] = ",.0f"
        p["x_axis_time_format"] = "%m/%Y"
    chart.slice_name = titulo
    chart.params = dumps(p)
    # O frontend reconstruirá a consulta com os novos parâmetros e filtros.
    if hasattr(chart, "query_context"):
        chart.query_context = None


def main():
    from superset.app import create_app
    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
        from superset.connectors.sqla.models import SqlaTable, SqlMetric

        # Portões de segurança: só prosseguir no banco/dataset/painel esperado.
        banco = db.session.query(Database).filter_by(database_name=BANCO).one()
        ds = db.session.query(SqlaTable).filter_by(
            database_id=banco.id, schema="analytics", table_name=DATASET
        ).one()
        dashboard = db.session.query(Dashboard).filter_by(slug=SLUG).one()
        originais = list(dashboard.slices)
        if not originais or any(
            c.datasource_id != ds.id or c.datasource_type != "table"
            for c in originais
        ):
            raise RuntimeError("Painel não corresponde exclusivamente ao dataset demo.")
        colunas = {c.column_name for c in ds.columns}
        exigidas = {"data", "unidade", "toneladas", "meta_toneladas", "litros",
                    "custo", "referencia"}
        if not exigidas <= colunas:
            raise RuntimeError(f"Colunas ausentes: {exigidas-colunas}")
        if not any(c.column_name == "data" and c.is_dttm for c in ds.columns):
            raise RuntimeError("A coluna data precisa estar marcada como temporal.")

        # Cópia de segurança, sem credenciais, antes da primeira escrita.
        backup = {
            "dashboard_id": dashboard.id, "slug": dashboard.slug,
            "dashboard_title": dashboard.dashboard_title,
            "published": dashboard.published, "position_json": dashboard.position_json,
            "json_metadata": dashboard.json_metadata, "css": dashboard.css,
            "charts": [{"id": c.id, "slice_name": c.slice_name, "params": c.params,
                        "viz_type": c.viz_type,
                        "query_context": getattr(c, "query_context", None)}
                       for c in originais],
            "metrics": [{"metric_name": m.metric_name, "expression": m.expression,
                         "verbose_name": m.verbose_name} for m in ds.metrics],
        }
        caminho = Path("/tmp") / ("frota_executivo_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json")
        caminho.write_text(dumps(backup), encoding="utf-8")
        print(f"BACKUP: {caminho}", flush=True)

        try:
            # Usar nomes de métricas existentes; não alterar expressões homologadas.
            metrics = {m.metric_name: m for m in ds.metrics}
            required_metrics = {"meta_total", "producao_total", "atingimento_pct",
                                "consumo_total", "custo_total", "custo_por_tonelada"}
            if not required_metrics <= metrics.keys():
                raise RuntimeError(f"Métricas ausentes: {required_metrics-metrics.keys()}")
            for name, (expr, label) in NOVAS_METRICAS.items():
                m = metrics.get(name)
                if m is None:
                    m = SqlMetric(table_id=ds.id, metric_name=name)
                    db.session.add(m)
                elif m.expression.strip() != expr:
                    raise RuntimeError(f"Métrica existente diverge: {name}")
                m.expression = expr
                m.verbose_name = label
                metrics[name] = m
            db.session.flush()

            kpi = next(c for c in originais if c.viz_type == "big_number_total")
            linha = next(c for c in originais if c.viz_type == "echarts_timeseries_line")
            bar = next(c for c in originais if c.viz_type == "echarts_timeseries_bar"
                       and possui_metrica(c, "custo_por_tonelada"))
            bases = {"kpi": params(kpi), "linha": params(linha), "barra": params(bar)}
            usados = set()

            def obter(titulo, tipo, metrica=None):
                """Reaproveita charts exclusivos; se compartilhado, clona."""
                viz = {"kpi": "big_number_total", "linha": "echarts_timeseries_line",
                       "barra": "echarts_timeseries_bar"}[tipo]
                # Após uma reexecução, localizar pela métrica ou pelo título.
                candidatos = [
                    c for c in originais if c.id not in usados and c.viz_type == viz
                    and (c.slice_name == titulo or metrica is None or possui_metrica(c, metrica))
                ]
                candidatos.sort(key=lambda c: c.slice_name != titulo)
                c = next((x for x in candidatos
                          if not any(d.id != dashboard.id for d in x.dashboards)), None)
                if c is None:
                    c = Slice(slice_name=titulo, viz_type=viz, datasource_type="table",
                              datasource_id=ds.id, datasource_name=ds.table_name, params="{}")
                    # Mantém atribuição e UUID usando defaults do próprio Superset.
                    c.owners = list(dashboard.owners)
                    db.session.add(c)
                    db.session.flush()
                usados.add(c.id)
                return c

            charts = []
            for titulo, metrica, fmt in KPIS:
                c = obter(titulo, "kpi", metrica)
                configurar_chart(c, bases["kpi"], ds.id, titulo, metrica, fmt)
                charts.append(c)

            titulo = "Produção e meta | histórico mensal (t)"
            c = obter(titulo, "linha")
            configurar_chart(c, bases["linha"], ds.id, titulo, historico=True)
            hist_id = c.id
            charts.append(c)
            for titulo, metrica, fmt in BARRAS:
                c = obter(titulo, "barra", metrica)
                configurar_chart(c, bases["barra"], ds.id, titulo, metrica, fmt, barra=True)
                charts.append(c)

            # Preservar o CSS, a marca e as demais configurações do dashboard.
            meta = json.loads(dashboard.json_metadata or "{}")
            meta["color_scheme"] = PALETA
            colors = {
                "Producao Total": "#E9BD38", "Produção Total": "#E9BD38",
                "Meta Total": "#555555", "Custo Por Tonelada": "#E9BD38",
                "Atingimento Pct": "#E9BD38", "Desvio de consumo": "#E9BD38",
            }
            for key, color in (("producao_total", "#E9BD38"), ("meta_total", "#555555"),
                               ("custo_por_tonelada", "#E9BD38"),
                               ("atingimento_pct", "#E9BD38"),
                               ("desvio_consumo_exec", "#E9BD38")):
                m = metrics[key]
                colors[key] = color
                if m.verbose_name:
                    colors[m.verbose_name] = color
            meta["label_colors"] = colors
            meta["shared_label_colors"] = colors
            ids = [c.id for c in charts]
            meta["native_filter_configuration"] = filtros(ds.id, ids, hist_id)
            # Configurações antigas de escopo podem referir charts desassociados.
            # Não alterar filtros de nenhum outro dashboard.
            meta["chart_configuration"] = {}
            dashboard.position_json = dumps(layout(charts, dashboard.dashboard_title))
            dashboard.json_metadata = dumps(meta)
            dashboard.slices = charts
            # Manter publicado/despublicado como estava; não expor acesso novo.
            db.session.flush()
            assert len(charts) == 12 and len(set(ids)) == 12
            db.session.commit()
            print("EXECUTIVO ATUALIZADO: 8 indicadores, 4 gráficos, 2 filtros.")
            print(f"Dashboard: /superset/dashboard/{SLUG}/")
            print("Nenhum dado operacional ou sintético foi modificado.")
        except Exception:
            db.session.rollback()
            raise


def self_test():
    """Teste independente da estrutura do layout/formatos/filtros, sem banco."""
    from types import SimpleNamespace
    charts = [SimpleNamespace(id=i, slice_name=f"Chart {i}") for i in range(1, 13)]
    p = layout(charts, "Teste")
    assert len([node for node in p.values() if isinstance(node, dict) and
                node.get("type") == "CHART"]) == 12
    for row in p["GRID_ID"]["children"]:
        assert sum(p[c]["meta"]["width"] for c in p[row]["children"]) == 12
    fs = filtros(1, list(range(1, 13)), 9)
    assert fs[0]["scope"]["excluded"] == [9]
    assert fs[0]["defaultDataMask"]["extraFormData"]["time_range"] == PERIODO_PADRAO
    assert len(fs[1]["chartsInScope"]) == 12
    c = charts[0]
    configurar_chart(c, {"metric": "producao_total", "adhoc_filters": []},
                     1, "Meta (t)", "meta_total", ",.0f")
    assert json.loads(c.params)["metric"] == "meta_total"
    assert json.loads(c.params)["color_scheme"] == PALETA
    print("OK: layout, escopo, parâmetros e formatos. Sem teste de Superset real.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
    else:
        main()
