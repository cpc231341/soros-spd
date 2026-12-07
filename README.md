# AMpolo

Protótipo de logística distribuída de soros antivenenos no Amazonas, desenvolvido na
disciplina de Sistemas Paralelos e Distribuídos da UEA. A aplicação da equipe registra
estoques por lote, pedidos, remessas e atendimentos. Cada unidade mantém seu diário de
eventos em SQLite e sincroniza os registros com os nós vizinhos. O projeto também
inclui vigilância regional, cálculo paralelo de postos críticos e uma aplicação
cidadã para classificação de imagens e consulta de disponibilidade.

| Diretório | Componente |
| --- | --- |
| [`sistema/`](sistema/) | Rede de unidades, API FastAPI, sincronização e testes |
| [`packages/web/`](packages/web/) | Interface web da equipe em Vue e TypeScript |
| [`picada/`](picada/) | Aplicação cidadã **Fui picado** |

## Pré-requisitos

- Python 3.10 ou superior para a rede de unidades.
- Node.js 20.19 ou superior na linha 20, ou 22.12 ou superior, e npm para a interface da equipe.
- Os comandos abaixo usam PowerShell no Windows. Em Linux ou macOS, o executável
  do ambiente virtual fica em `.venv/bin/python`.

## 1. Iniciar a rede de unidades

Em um terminal, a partir da raiz do repositório:

```powershell
cd sistema
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m soro rede
```

Deixe esse terminal aberto. A configuração padrão inicia oito nós, um processo por
unidade, nas portas `8000` a `8007`. Os bancos ficam em `sistema/dados/` e são
reutilizados ao reiniciar a rede.

| Unidade | Porta | Identificador |
| --- | --- | --- |
| FVS-RCP | 8000 | `fvs` |
| Polo Tabatinga | 8001 | `tabatinga` |
| Benjamin Constant | 8002 | `benjamin` |
| Atalaia do Norte | 8003 | `atalaia` |
| Umariaçu | 8004 | `umariacu` |
| Polo Tefé | 8005 | `tefe` |
| Alvarães | 8006 | `alvaraes` |
| Uarini | 8007 | `uarini` |

Para verificar a rede, abra a [identificação da FVS](http://127.0.0.1:8000/api/info)
ou a [documentação interativa da API](http://127.0.0.1:8000/docs).

### Carregar contas e dados de demonstração

Em outro terminal, com a rede em execução, rode a partir da raiz:

```powershell
cd sistema
.\.venv\Scripts\python.exe -m soro exemplo
```

O comando grava dados de exemplo. Use-o em uma rede de demonstração. O terminal
informa a senha das contas criadas. Entre no nó correspondente ao login, por
exemplo `gestor` na FVS, `coord.tabatinga` em Tabatinga ou `prof.atalaia` em Atalaia.
Se as contas já existem no banco, basta usá-las ao reiniciar.

## 2. Iniciar a aplicação da equipe

Em outro terminal, na raiz do repositório:

```powershell
npm ci
npm run dev --workspace=packages/web -- --port 5173 --strictPort
```

Abra a [interface da FVS](http://localhost:5173/). Por padrão, o Vite encaminha
`/api` para a FVS na porta `8000`.

Para abrir Tabatinga ao mesmo tempo, execute em outro terminal na raiz:

```powershell
$env:AMPOLO_API_TARGET = 'http://127.0.0.1:8001'
npm run dev --workspace=packages/web -- --port 5174 --strictPort
```

Abra a [interface de Tabatinga](http://localhost:5174/) e entre com a conta do polo.
O endereço [`/api/info` de Tabatinga](http://localhost:5174/api/info) deve retornar
`"id": "tabatinga"`.

Para acessar a FVS pelo celular na mesma rede local, acrescente `--host 0.0.0.0`
ao primeiro comando do Vite e abra no celular o endereço HTTP que o terminal
mostrar na linha **Network**.

## 3. Iniciar a aplicação cidadã (opcional)

Com a rede de unidades em execução, abra um terminal na raiz:

```powershell
cd picada
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch torchvision fastapi uvicorn pillow python-multipart matplotlib
.\.venv\Scripts\python.exe app.py
```

Abra a [aplicação Fui picado](http://127.0.0.1:8100/). Ela consulta a API pública
da FVS por padrão. Para consultar outro nó, defina `AMPOLO_URL` antes de executar
`app.py`.

A classificação de fotografias exige `picada/modelo/modelo.pt`, que fica fora do
Git. Se os pesos estiverem ausentes, obtenha o arquivo da equipe ou siga o fluxo
de coleta e treinamento no [README do módulo cidadão](picada/README.md).

## Testes e avaliação experimental

Na pasta `sistema/`, usando o ambiente virtual criado na primeira etapa:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m soro avaliar --saida "$env:TEMP\ampolo-avaliacao.json"
```

A avaliação inicia processos com bancos temporários e registra continuidade durante
falhas, convergência, reenvios, conservação de estoque e desempenho do cálculo
paralelo. O caminho indicado em `--saida` separa a nova medição do relatório
versionado. Para acompanhar a rede em execução, consulte a
[sincronização da FVS](http://127.0.0.1:8000/api/sincronizacao) e sua
[auditoria de conservação](http://127.0.0.1:8000/api/invariante).

## Documentação

- [Backend, configuração da rede e contas de demonstração](sistema/README.md)
- [Garantias da sincronização](sistema/docs/garantias-da-sincronizacao.md)
- [Relógio lógico de Lamport](sistema/docs/relogio-de-lamport.md)
- [Aplicação cidadã e treinamento do classificador](picada/README.md)
