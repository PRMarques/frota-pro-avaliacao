from superset.app import create_app

app = create_app()

with app.app_context():

    from superset import db
    from superset.models.core import Database
    from superset.connectors.sqla.models import SqlaTable, SqlMetric

    banco = db.session.query(Database).filter_by(
        database_name="Frota Pro Demo"
    ).first()

    if banco is None:
        raise RuntimeError("Conexao Frota Pro Demo nao cadastrada.")

    # Metricas calculadas sobre os totais do periodo.
    # Evita calcular medias simples de percentuais.

    datasets = {
        "vw_executivo": {
            "producao_total": "SUM(toneladas)",
            "meta_total": "SUM(meta_toneladas)",
            "consumo_total": "SUM(litros)",
            "custo_total": "SUM(custo)",
            "atingimento_pct": "100.0 * SUM(toneladas) / NULLIF(SUM(meta_toneladas), 0)",
            "litros_por_tonelada": "SUM(litros) / NULLIF(SUM(toneladas), 0)",
            "custo_por_tonelada": "SUM(custo) / NULLIF(SUM(toneladas), 0)",
            "custo_por_litro": "SUM(custo) / NULLIF(SUM(litros), 0)"
        },

        "vw_eficiencia": {
            "consumo_real": "SUM(litros)",
            "consumo_referencia": "SUM(litros_referencia)",
            "desvio_litros": "SUM(desvio_litros)",
            "desvio_pct": "100.0 * SUM(desvio_litros) / NULLIF(SUM(litros_referencia), 0)",
            "litros_hora": "SUM(litros) FILTER (WHERE metrica = 'h') / NULLIF(SUM(horas_trabalhadas) FILTER (WHERE metrica = 'h'), 0)",
            "km_litro": "SUM(km) FILTER (WHERE metrica = 'km') / NULLIF(SUM(litros) FILTER (WHERE metrica = 'km'), 0)",
            "custo_excedente": "SUM(custo_excedente_estimado)"
        },

        "vw_disponibilidade": {
            "horas_programadas": "SUM(horas_programadas)",
            "horas_trabalhadas": "SUM(horas_trabalhadas)",
            "horas_corretiva": "SUM(horas_corretiva)",
            "horas_ociosas": "SUM(horas_ociosas)",
            "disponibilidade_pct": "100.0 * SUM(horas_disponiveis) / NULLIF(SUM(horas_programadas), 0)",
            "utilizacao_pct": "100.0 * SUM(horas_trabalhadas) / NULLIF(SUM(horas_disponiveis), 0)"
        },

        "vw_estoque": {
            "saldo_litros": "SUM(saldo_litros)",
            "saldo_valor": "SUM(saldo_valor)",
            "ocupacao_pct": "100.0 * SUM(saldo_litros) / NULLIF(SUM(capacidade_litros), 0)"
        },

        "vw_movimentacoes": {
            "volume_comprado": "SUM(CASE WHEN tipo = 'COMPRA' THEN litros ELSE 0 END)",
            "volume_consumido": "SUM(CASE WHEN tipo = 'CONSUMO' THEN litros ELSE 0 END)",
            "volume_transferido": "SUM(CASE WHEN tipo = 'TRANSFERENCIA' THEN litros ELSE 0 END)",
            "valor_compras": "SUM(CASE WHEN tipo = 'COMPRA' THEN valor ELSE 0 END)"
        },

        "vw_mobilizacao": {
            "total_viagens": "COUNT(DISTINCT mobilizacao_id)",
            "distancia_total": "SUM(km_total)",
            "consumo_total": "SUM(litros)",
            "custo_diesel": "SUM(custo_diesel)",
            "km_litro": "SUM(km_total) / NULLIF(SUM(litros), 0)",
            "custo_km": "SUM(custo_diesel) / NULLIF(SUM(km_total), 0)"
        }
    }

    total_metricas = 0

    for nome, metricas in datasets.items():

        tabela = db.session.query(SqlaTable).filter_by(
            database_id=banco.id,
            schema="analytics",
            table_name=nome
        ).first()

        if tabela is None:

            tabela = SqlaTable(
                table_name=nome,
                schema="analytics",
                database=banco
            )

            db.session.add(tabela)
            db.session.flush()

        # Importa as colunas e os tipos do PostgreSQL.
        tabela.fetch_metadata()
        tabela.main_dttm_col = "data"

        for nome_metrica, expressao in metricas.items():

            metrica = db.session.query(SqlMetric).filter_by(
                table_id=tabela.id,
                metric_name=nome_metrica
            ).first()

            if metrica is None:

                metrica = SqlMetric(
                    table_id=tabela.id,
                    metric_name=nome_metrica
                )

            metrica.expression = expressao
            metrica.verbose_name = nome_metrica.replace("_", " ").title()

            db.session.add(metrica)
            total_metricas += 1

        db.session.flush()

        print(
            f"OK: {nome} | "
            f"ID: {tabela.id} | "
            f"Metricas: {len(metricas)}"
        )

    db.session.commit()

    print("=" * 50)
    print(f"DATASETS CADASTRADOS: {len(datasets)}")
    print(f"METRICAS CADASTRADAS: {total_metricas}")
    print("CADASTRAMENTO CONCLUIDO")

