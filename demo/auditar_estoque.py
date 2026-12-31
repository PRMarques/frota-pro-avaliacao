"""
Frota Pro - Auditoria independente de estoque.

Reconstrói os saldos a partir das movimentações,
validando a capacidade física após cada evento.
Não consulta APIs externas nem o banco operacional.
"""

import csv
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

# Localização dos dados sintéticos.
BASE = Path(__file__).resolve().parent / "dados"

# Capacidade física individual de cada tanque.
capacidades = {
    "T1": 15000,
    "T2": 15000,
    "T3": 20000,
    "T4": 25000,
    "T5": 25000,
    **{f"C{i}": 2000 for i in range(1, 6)}
}

# Estruturas independentes do gerador.
saldos = defaultdict(Decimal)
maximos = defaultdict(Decimal)
erros = []
fechamentos = {}
abertura = Decimal(0)
valor_abertura = Decimal(0)
total = 0

# Verifica o saldo imediatamente após cada evento.
def conferir(tanque, evento):
    saldo = saldos[tanque]
    capacidade = capacidades[tanque]

    maximos[tanque] = max(maximos[tanque], saldo)

    if saldo < 0 or saldo > capacidade:
        erros.append(
            f"Evento {evento}: {tanque} | "
            f"Saldo={saldo} | Limite={capacidade}"
        )

# Reconstrói as movimentações na ordem original.
with (BASE / "movimentos.csv").open(
    encoding="utf-8", newline=""
) as arquivo:

    movimentos = sorted(
        csv.DictReader(arquivo),
        key=lambda x: int(x["id"])
    )

    for m in movimentos:
        total += 1
        tipo = m["tipo"]
        origem = m["origem"]
        destino = m["destino"]
        litros = Decimal(m["litros"])

        # Bloqueia volumes inválidos.
        if litros <= 0:
            erros.append(f"Volume invalido: {m['id']}")
            continue

        # Impede movimentações anteriores ao marco zero.
        if m["data"] < "2025-01-01":
            erros.append(f"Data invalida: {m['id']}")

        if tipo == "ABERTURA":
            abertura += litros
            valor_abertura += Decimal(m["valor"])

            if m["data"] != "2025-01-01":
                erros.append(f"Abertura invalida: {m['id']}")

        # Entradas aumentam o estoque.
        if tipo in ("ABERTURA", "COMPRA"):
            saldos[destino] += litros
            conferir(destino, m["id"])

        # Transferências movimentam dois tanques,
        # sem representar consumo de combustível.
        elif tipo == "TRANSFERENCIA":
            if origem == destino:
                erros.append(f"Transferencia invalida: {m['id']}")

            saldos[origem] -= litros
            conferir(origem, m["id"])

            saldos[destino] += litros
            conferir(destino, m["id"])

        # Abastecimentos retiram combustível do estoque.
        elif tipo == "CONSUMO":
            saldos[origem] -= litros
            conferir(origem, m["id"])

        else:
            erros.append(f"Tipo desconhecido: {m['id']}")

        # Preserva o último saldo de cada dia.
        fechamentos[m["data"]] = {
            t: saldos[t] for t in capacidades
        }

# Confere os valores iniciais acordados.
if abertura != Decimal("70000"):
    erros.append("Volume inicial divergente.")

if valor_abertura != Decimal("420000"):
    erros.append("Valor inicial divergente.")

# Compara a reconstrução independente com os
# fechamentos diários produzidos pelo gerador.
ultimo = {t: Decimal(0) for t in capacidades}

with (BASE / "estoque.csv").open(
    encoding="utf-8", newline=""
) as arquivo:

    for linha in csv.DictReader(arquivo):
        data = linha["data"]
        tanque = linha["tanque"]
        saldo = Decimal(linha["litros"])

        if data in fechamentos:
            ultimo = fechamentos[data]

        if saldo != ultimo[tanque]:
            erros.append(
                f"Fechamento divergente: {data} {tanque}"
            )

# Apresenta o resultado individual por tanque.
print("\nAUDITORIA DE ESTOQUE - FROTA PRO")
print("-" * 65)

for tanque, capacidade in capacidades.items():
    print(
        f"{tanque:4} | "
        f"Limite: {capacidade:>6} L | "
        f"Maximo: {maximos[tanque]:>6} L | "
        f"Final: {saldos[tanque]:>6} L"
    )

print("-" * 65)
print("Movimentacoes auditadas:", total)
print("Estoque inicial:", abertura)
print("Valor inicial:", valor_abertura)
print("Estoque final:", sum(saldos.values()))
print("Inconsistencias:", len(erros))

for erro in erros[:20]:
    print(erro)

if erros:
    raise SystemExit("REPROVADO")

print("APROVADO: auditoria sem inconsistencias.")
