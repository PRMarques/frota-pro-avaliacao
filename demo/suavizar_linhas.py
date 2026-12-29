# -*- coding: utf-8 -*-
"""Frota Pró | Suavização exclusivamente visual dos gráficos de linha demo."""
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

BANCO = "Frota Pro Demo"
LINHA = "echarts_timeseries_line"
SUAVE = "echarts_timeseries_smooth"


def suavizar(parametros):
    """Mantém métricas, datas, filtros e cores; troca apenas o tipo visual."""
    p = json.loads(parametros or "{}")
    if not isinstance(p, dict):
        raise ValueError("Parâmetros do gráfico inválidos.")
    p["viz_type"] = SUAVE
    return json.dumps(p, ensure_ascii=False)


def main():
    from superset.app import create_app
    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.connectors.sqla.models import SqlaTable

        # Só permitir charts vinculados ao banco lógico demonstrativo.
        banco = db.session.query(Database).filter_by(database_name=BANCO).one()
        ids = {d.id for d in db.session.query(SqlaTable).filter_by(database_id=banco.id)}

        def demo(p):
            return (
                (p.slug or "").startswith("frota-pro-")
                and bool(p.slices)
                and all(c.datasource_type == "table" and c.datasource_id in ids
                        for c in p.slices)
            )

        paineis = [p for p in db.session.query(Dashboard).all() if demo(p)]
        charts = {c.id: c for p in paineis for c in p.slices
                  if c.viz_type == LINHA and all(demo(d) for d in c.dashboards)}
        # Salvar configuração antiga para reversão, sem tocar os dados do DW.
        path = Path("/tmp") / (
            "frota_linhas_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json"
        )
        path.write_text(json.dumps([
            {"id": c.id, "nome": c.slice_name, "viz_type": c.viz_type,
             "params": c.params, "query_context": getattr(c, "query_context", None)}
            for c in charts.values()
        ], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"BACKUP: {path}", flush=True)

        try:
            for c in charts.values():
                c.params = suavizar(c.params)
                c.viz_type = SUAVE
                if hasattr(c, "query_context"):
                    c.query_context = None
                print(f"SUAVIZADO: {c.slice_name}")
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        print(f"CONCLUIDO: {len(charts)} graficos de linha modificados.")
        print("Apenas a interpolacao visual; nenhum valor foi alterado.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        p = {"viz_type": LINHA, "metrics": ["consumo_total"],
             "time_range": "2025-01-01 : 2026-12-29", "color_scheme": "explodata"}
        esperado = dict(p, viz_type=SUAVE)
        assert json.loads(suavizar(json.dumps(p))) == esperado
        print("OK: somente tipo visual alterado.")
    else:
        main()
