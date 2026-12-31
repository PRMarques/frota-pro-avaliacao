# Frota Pro | demo/carregar_postgres.py | Demonstração isolada com dados sintéticos.
"""Carga exclusiva em banco demo. Usa apenas a configuração da demonstração."""
# A conexão usa senha de ambiente e porta exclusiva da demonstração.
import csv, os
from pathlib import Path
import psycopg
from psycopg import sql
p=Path(__file__).parent/'dados'
# A transação verifica o nome do banco antes de executar DDL destrutivo nas tabelas demo.
with psycopg.connect(host='127.0.0.1',port=int(os.environ['FROTA_DEMO_PORT']),dbname='frota_demo',user='demo',password=os.environ['FROTA_DEMO_PASSWORD']) as c:
 with c.cursor() as cur:
  cur.execute('select current_database()'); assert cur.fetchone()[0]=='frota_demo'
  # Remove a visão dependente antes de recriar tabelas de demonstração.
  cur.execute('create schema if not exists gold')
  # Carrega CSV por COPY; identificadores SQL são escapados pelo driver.
  cur.execute('drop view if exists gold.vw_consumo_diario')
  for f in sorted(p.glob('*.csv')):
   with f.open(encoding='utf8') as h:
    cols=next(csv.reader(h)); h.seek(0)
    # As tabelas de entrada usam texto; a visão converte explicitamente os campos numéricos.
    table=sql.Identifier('gold',f.stem)
    cur.execute(sql.SQL('drop table if exists {}').format(table))
    cur.execute(sql.SQL('create table {} ({})').format(table,sql.SQL(',').join(sql.SQL('{} text').format(sql.Identifier(k)) for k in cols)))
    # Transfere blocos do arquivo para evitar uma única leitura integral.
    with cur.copy(sql.SQL('copy {} from stdin with (format csv, header true)').format(table)) as cp:
     # Agrega consumo por dia e unidade; esta visão não é um modelo dimensional completo.
     while chunk:=h.read(65536):cp.write(chunk)
  cur.execute('''create or replace view gold.vw_consumo_diario as select data::date dia, unidade, sum(litros::numeric) litros, sum(custo::numeric) custo, sum(horas::numeric) horas, sum(referencia_litros::numeric) referencia from gold.operacao group by 1,2''')
