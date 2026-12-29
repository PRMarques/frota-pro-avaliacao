# Frota Pró | ExploData
**Demonstração técnica de inteligência operacional — dados 100% sintéticos.**

## Problema de negócio
Acompanhar produção, diesel, eficiência por equipamento, estoque e mobilização,
identificando desvios de custo e disponibilidade em cinco pedreiras fictícias.
Período: 01/01/2025 a 28/12/2026. 50 equipamentos, 36.350 jornadas e 30.892
movimentações. Não representa operação, desempenho ou resultado financeiro de cliente.

## Arquitetura
O projeto operacional privado integra a Sync API CTASmart por Python;
persiste Bronze em JSON, Silver normalizado e Gold no PostgreSQL. A demo
usa dados fictícios, sem credenciais ou acesso à API. Gold contém os CSVs
de origem demonstrativa; DW usa dimensões e fatos tipados; analytics fornece
views para os dashboards no Apache Superset. Docker isola os ambientes.

## Regras e validações
- Estoque: abertura 70.000 L em 01/01/2025, entradas 3.982.375 L,
  consumo 3.971.987 L, saldo 80.388 L; transferências não duplicam consumo.
- Reposição: cenário separado por unidade, prazo de dois dias, pontos nominais de 3.000/4.000 L, antecipação de risco e lote compatível com capacidade. Recebimentos hipotéticos não alteram o PEPS original. Alertas são recomendações, não pedidos reais.
- PEPS: lotes e custos rastreáveis; custo de consumo R$ 24.092.858,15.
  Saldo valorizado R$ 491.058,84.
- Horímetros e odômetros: métricas L/h e km/L distintas.
  Perfuratriz pneumática tem consumo indireto via compressor.
- Produção: metas por dias operacionais e premissas simuladas de capacidade.
- Disponibilidade: jornada = trabalho + corretiva + preventiva + reserva + espera.
  A evolução de manutenção 2025–2026 é cenário hipotético da ExploData,
  não prova de economia, e não altera consumo nem produção já validados.
- Mobilização: combustível da prancha separado da operação do equipamento;
  quatro deslocamentos, 960 km, 645 L; CAT D6 alocado em cinco unidades.
- Razões de somas: os indicadores ponderam litros, toneladas ou horas.
- Divergências reais de estoque anteriores a 2025 não foram corrigidas ou usadas
  no custo demonstrativo. A operação CTASmart é preservada.

## Painéis
1. Executivo; 2. Combustível; 3. Eficiência; 4. Estoque;
5. Disponibilidade; 6. Mobilização. A Central reutiliza os gráficos em seis abas.
Período e unidade se aplicam aos gráficos compatíveis; históricos completos e
saldos de fechamento preservam exclusões declaradas nos painéis.

## Reproduzir a partir do snapshot
Pré-requisitos: Docker, PostgreSQL 16 e Superset compatível com a exportação.
1. Crie um PostgreSQL **novo, demonstrativo** chamado frota_demo e usuário demo;
   use senha local independente. Nunca restaure sobre o banco operacional.
2. Copie o dump `banco/frota_demo.dump` ao novo container e execute:
   `pg_restore --no-owner --no-acl -U demo -d frota_demo /tmp/frota_demo.dump`.
   O arquivo já contém Gold, DW, analytics e as views gerenciais.
3. Configure o Superset e a conexão PostgreSQL do ambiente novo. Importe
   `bi/superset_demo.zip` pela interface de dashboards e informe a nova senha.
   A URI exportada usa o hostname do container de referência; ajuste conforme a rede.
4. A logo e a configuração de cores do ambiente precisam ser aplicadas quando
   o Superset é instalado do zero; os layouts e filtros constam na exportação.
5. Os scripts originais em `demo/` documentam geração, carga e etapas de BI.
   Use o snapshot como via principal para reproduzir a versão final. Não execute
   o pipeline operacional. Regenerar a demo exige rerodar as cargas e scripts
   gerenciais. Os comandos com nomes de containers pressupõem o ambiente local
   do autor; adapte-os em uma instalação isolada.
6. Verifique os totais e os sete dashboards do `aceite_bi.json`.

## Portfólio
Abra `portfolio/index.html` localmente. A página é segura para publicação
somente após revisão do proprietário. Ela não contém acesso ao Superset ou
credenciais e não depende do banco. Os dashboards SQL permanecem na demo local.

## Limitações e próximos passos
- Dados e referências de consumo simulados, não parâmetros homologados de OEM.
- Histórico de movimentação desta versão segue o cenário sintético atual,
  não a reconstrução de alocações históricas da CTASmart.
- Não há módulo de entrada de produção ou dimensionador de frota integrado ao
  banco nesta entrega; são evoluções previstas.
- O export e o inventário são verificados, mas uma restauração completa em
  instalação nova e a renderização da Central requerem aceite local.
- O código da integração real está no backup privado selecionado; não publique
  esse arquivo. Revise a cópia de avaliação antes de conceder acesso.

Autor: Paulo Renato Marques — Engenharia de Dados | Operações Industriais | ExploData.
