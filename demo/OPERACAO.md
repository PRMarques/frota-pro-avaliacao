# Frota Pró | Reinício da demonstração

Para a instalação existente no Docker Desktop com Windows e PowerShell. Para uma instalação nova, siga o README da raiz. Este procedimento não restaura o banco e não redefine as permissões.

## Iniciar e validar

1. Com o Docker Desktop ativo, execute na raiz do projeto `./demo/Iniciar-Demo.ps1`.
2. Entre em http://localhost:8092/login/ com a conta de demonstração. Confira os sete painéis e aplique os filtros de unidade e período.
3. Para uma sessão externa temporária, após revisar os acessos e confirmar que há somente dados fictícios, execute `./demo/Iniciar-Demo.ps1 -Tunel`. A URL ficará pública e o login do Superset deve continuar obrigatório.
4. Teste em uma aba privada pelo 4G/5G. O retorno OK em /health confirma a resposta do serviço. Confira também login, filtros e gráficos antes de compartilhar.
5. Ao encerrar, execute `docker stop explodata_tunnel`, inclusive se a validação externa falhar. A URL é temporária. Não versionar links de acesso nem senhas. O servidor de desenvolvimento e o túnel temporário são para demonstrações supervisionadas.

## Gráficos sem acesso para o perfil de cliente

O ajuste de acesso fica nos metadados do Superset. Não presuma que a importação dos dashboards restaure os perfis.

1. No ambiente da demonstração, confira com o administrador o nome e a conexão de cada dataset afetado. Na instalação original eram os IDs 8 e 9 da conexão Frota Pro Demo. Os IDs podem mudar após a importação.
2. Em Security > List Roles, edite o perfil personalizado ExploData_Cliente. Preserve as permissões atuais e adicione apenas as permissões datasource access das duas fontes confirmadas. Não conceda acesso global nem ao banco operacional.
3. Verifique a associação da conta cliente ao perfil. Saia e entre novamente como cliente e confira os gráficos afetados. Se o erro persistir, registre a mensagem do gráfico antes de alterar outras permissões.
