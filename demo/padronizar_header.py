# -*- coding: utf-8 -*-
"""Frota Pró | Padroniza a identidade visual dos dashboards demo do Superset.

A folha de estilo (CSS) do Executivo, já aprovada no navegador, é a fonte.
O script modifica somente Dashboard.css no metadado do Superset demonstrativo.
Não muda consultas, dados, filtros, gráficos, usuários ou configurações da integração de abastecimento.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

BANCO_DEMO = "Frota Pro Demo"
DASHBOARD_MODELO = "frota-pro-executivo"


def pertence_ao_demo(painel, ids_demo):
    """Exige identificação Frota Pro e todos os gráficos no banco demo."""
    nome = (painel.dashboard_title or "").strip().casefold()
    slug = (painel.slug or "").strip().casefold()
    identificado = nome.startswith("frota pro |") or slug.startswith("frota-pro-")
    charts = list(painel.slices)
    return identificado and bool(charts) and all(
        c.datasource_type == "table" and c.datasource_id in ids_demo
        for c in charts
    )


def main():
    from superset.app import create_app
    app = create_app()
    with app.app_context():
        from superset import db
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.connectors.sqla.models import SqlaTable

        # Confirmar explicitamente o banco lógico demonstrativo.
        banco = db.session.query(Database).filter_by(database_name=BANCO_DEMO).one()
        ids_demo = {
            t.id for t in db.session.query(SqlaTable).filter_by(database_id=banco.id).all()
        }
        modelo = db.session.query(Dashboard).filter_by(slug=DASHBOARD_MODELO).one()
        if not pertence_ao_demo(modelo, ids_demo):
            raise RuntimeError("O painel modelo não pertence exclusivamente ao demo.")

        css = modelo.css or ""
        # Não sobrescrever os estilos se a fonte aprovada estiver vazia.
        if not css.strip():
            raise RuntimeError("CSS do Executivo vazio. Nenhum painel foi modificado.")

        paineis = [
            p for p in db.session.query(Dashboard).all()
            if pertence_ao_demo(p, ids_demo)
        ]
        # Backup das folhas anteriores para eventual restauração.
        backup = Path("/tmp") / (
            "frota_pro_css_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".json"
        )
        backup.write_text(json.dumps([
            {"id": p.id, "slug": p.slug, "titulo": p.dashboard_title, "css": p.css}
            for p in paineis
        ], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"BACKUP: {backup}", flush=True)

        try:
            total = 0
            for p in paineis:
                # Idempotência: não escrever novamente o mesmo conteúdo.
                if p.css != css:
                    p.css = css
                    total += 1
                    print(f"ATUALIZADO: {p.dashboard_title}")
                else:
                    print(f"JA PADRONIZADO: {p.dashboard_title}")
            db.session.flush()
            assert all(p.css == css for p in paineis)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        print(f"PADRAO EXPLODATA: {len(paineis)} dashboards; {total} alterados.")
        print("Somente CSS. Nenhum dado ou configuracao operacional alterado.")


def testar():
    """Teste local do perímetro de segurança, sem depender do Superset."""
    from types import SimpleNamespace as NS
    chart_demo = NS(datasource_type="table", datasource_id=1)
    chart_real = NS(datasource_type="table", datasource_id=2)
    p = NS(dashboard_title="Frota Pro | 02 - Combustivel", slug="frota-pro-combustivel",
           slices=[chart_demo])
    assert pertence_ao_demo(p, {1})
    p.slices.append(chart_real)
    assert not pertence_ao_demo(p, {1})
    p.slices = []
    assert not pertence_ao_demo(p, {1})
    p.slices = [chart_demo]
    p.dashboard_title, p.slug = "Outro projeto", "outro"
    assert not pertence_ao_demo(p, {1})
    print("OK: teste do escopo de dashboards.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        testar()
    else:
        main()
