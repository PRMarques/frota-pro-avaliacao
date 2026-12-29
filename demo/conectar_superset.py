import os
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

url = URL.create(
    drivername="postgresql+psycopg2",
    username="demo",
    password=os.environ["PG_DEMO_PASSWORD"],
    host="frota_pro_demo_validado",
    port=5432,
    database="frota_demo"
)

with create_engine(url).connect() as conn:
    resultado = conn.exec_driver_sql(
        "SELECT COUNT(*) FROM analytics.vw_executivo"
    ).scalar()

    assert resultado == 3635
    print("CONEXAO APROVADA:", resultado, "registros")

from superset.app import create_app

app = create_app()

with app.app_context():
    from superset import db
    from superset.models.core import Database

    banco = db.session.query(Database).filter_by(
        database_name="Frota Pro Demo"
    ).first()

    if banco is None:
        banco = Database(database_name="Frota Pro Demo")

    banco.set_sqlalchemy_uri(
        url.render_as_string(hide_password=False)
    )

    db.session.add(banco)
    db.session.commit()

    print("Banco cadastrado no Superset.")

