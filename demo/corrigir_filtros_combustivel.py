# -*- coding: utf-8 -*-
"""Frota Pró | Recupera somente os filtros do painel 02.
Copia o padrão efetivamente funcional do Executivo, preservando os gráficos.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json

BANCO = "Frota Pro Demo"
EXEC = "frota-pro-executivo"
COMB = "frota-pro-combustivel"
PERIODO = "2026-12-01 : 2026-12-29"
LINHAS = {"echarts_timeseries_line", "echarts_timeseries_smooth"}


def main():
    from superset.app import create_app
    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.connectors.sqla.models import SqlaTable

        banco = db.session.query(Database).filter_by(database_name=BANCO).one()
        ds = db.session.query(SqlaTable).filter_by(
            database_id=banco.id, schema="analytics", table_name="vw_executivo"
        ).one()
        origem = db.session.query(Dashboard).filter_by(slug=EXEC).one()
        destino = db.session.query(Dashboard).filter_by(slug=COMB).one()
        assert origem.id != destino.id
        for dashboard in (origem, destino):
            if not dashboard.slices or any(
                c.datasource_type != "table" or c.datasource_id != ds.id
                for c in dashboard.slices
            ):
                raise RuntimeError("Dashboard fora do dataset demo esperado.")

        fonte = json.loads(origem.json_metadata or "{}")
        meta = json.loads(destino.json_metadata or "{}")
        filtros = fonte.get("native_filter_configuration") or []
        print("Filtros atuais do Executivo:", [f.get("name") for f in filtros])
        print("Filtros atuais do Combustivel:",
              [f.get("name") for f in meta.get("native_filter_configuration", [])])
        periodo = next((f for f in filtros if f.get("filterType") == "filter_time"), None)
        unidade = next((f for f in filtros if f.get("filterType") == "filter_select"
                       and any((t.get("column") or {}).get("name") == "unidade"
                               for t in f.get("targets", []))), None)
        if periodo is None or unidade is None:
            raise RuntimeError("Os dois filtros funcionais do Executivo não foram encontrados.")

        path = Path("/tmp") / (
            "frota_comb_filtros_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json"
        )
        path.write_text(destino.json_metadata or "{}", encoding="utf-8")
        print("BACKUP:", path)
        ids = [c.id for c in destino.slices]
        historicos = [c.id for c in destino.slices if c.viz_type in LINHAS]
        if len(historicos) != 2:
            raise RuntimeError("Esperados dois gráficos históricos no painel 02.")

        # Copiar a estrutura real dos filtros já homologados, e não um modelo
        # presumido. Novos IDs evitam reutilização de estados antigos no navegador.
        periodo, unidade = deepcopy(periodo), deepcopy(unidade)
        for f, nome, exc in [(periodo, "Período", historicos), (unidade, "Unidade", [])]:
            f["id"] = "NATIVE_FILTER-" + uuid4().hex
            f["name"] = nome
            f["scope"] = {"rootPath": ["ROOT_ID"], "excluded": exc}
            f["chartsInScope"] = [i for i in ids if i not in exc]
            f["tabsInScope"] = []
            f["cascadeParentIds"] = []

        # Dezembro de 2026, até a data de fechamento da base sintética.
        periodo["defaultDataMask"] = {"extraFormData": {"time_range": PERIODO},
                                      "filterState": {"value": PERIODO}, "ownState": {}}
        unidade["targets"] = [{"datasetId": ds.id, "column": {"name": "unidade"}}]
        unidade["defaultDataMask"] = {"extraFormData": {}, "filterState": {}, "ownState": {}}

        meta["native_filter_configuration"] = [periodo, unidade]
        # Reutilizar também a orientação da barra, se a versão a registrar.
        if "filter_bar_orientation" in fonte:
            meta["filter_bar_orientation"] = fonte["filter_bar_orientation"]
        # Não alterar CSS nem chart associations; somente o metadado de filtros.
        destino.json_metadata = json.dumps(meta, ensure_ascii=False)
        dashboard_id = destino.id
        db.session.commit()

        # Reconsulta após commit confirma que SQLite/metadata DB persistiu os filtros.
        db.session.expire_all()
        confirmado = db.session.query(Dashboard).filter_by(id=dashboard_id).one()
        cfg = json.loads(confirmado.json_metadata or "{}").get("native_filter_configuration", [])
        assert len(cfg) == 2
        assert {f["name"] for f in cfg} == {"Período", "Unidade"}
        for f in cfg:
            print("PERSISTIDO:", f["name"], "| charts:", f["chartsInScope"])
        print("OK: filtros do painel 02 gravados e relidos do banco de metadados.")


if __name__ == "__main__":
    main()
