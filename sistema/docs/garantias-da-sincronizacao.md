# Garantias da sincronização: relógio da rede, Lamport, assinatura, reservas e pedidos

Este documento resume o que foi acrescentado à sincronização dos nós na branch
`feat/relogios-e-consistencia`: o que cada parte resolve, onde está no código, como
é configurada e como é testada. O relógio de Lamport tem um documento próprio, com
mais detalhe: [relogio-de-lamport.md](relogio-de-lamport.md).

## Visão geral

| Parte | Problema que resolve | Código |
|---|---|---|
| Relógio da rede | cada máquina tem uma hora diferente; regras de validade e prazo discordam entre nós | `soro/relogio.py`, `soro/sincronizacao.py`, `soro/servidor.py` |
| Relógio de Lamport | ordem entre mudanças de nós diferentes sem usar a hora | `soro/no.py` (`lc_de`, `chave_lamport`, `ordem_alteracao`) |
| Assinatura HMAC | qualquer máquina que alcance a porta de um nó podia ler o diário e gravar eventos falsos | `soro/assinatura.py`, `soro/servidor.py`, `soro/sincronizacao.py` |
| Reserva no encaminhamento | dois postos com dado atrasado prometiam as mesmas ampolas | `soro/no.py` (`reservar`, `estados_reservas`, `liberar_reserva`) |
| Pedido com fornecedor fora do ar | um pedido ficava parado se o polo caísse | `soro/no.py` (`atendente_do_pedido`, `pedidos_abertos`) |
| Custo da sincronização | releituras do diário inteiro e métricas incompletas | `soro/diario.py`, `soro/no.py` (`_visao`), `soro/sincronizacao.py` |

Há dois "relógios" diferentes: o da rede estima a **hora**; o de Lamport dá a **ordem**.
A tabela comparativa está na seção 1 de [relogio-de-lamport.md](relogio-de-lamport.md).

## 1. Hora da rede (`relogio.py`)

**Problema.** Regras como validade de lote, "data futura", vigência de alerta, idade da
informação e prazo de reserva dependem do dia de hoje. Se cada nó usar o relógio da
própria máquina, dois nós podem discordar do mesmo lote (vencido num, válido noutro).

**Solução.** Cada nó estima quanto o seu relógio está adiantado ou atrasado em relação à
secretaria e soma essa correção ao relógio local. A estimativa usa o `POST /sync`, no
estilo de Cristian e do NTP:

```
t1  o nó envia o pedido            (relógio do nó)
t2  o vizinho recebe o pedido      (relógio do vizinho)
t3  o vizinho envia a resposta     (relógio do vizinho)
t4  o nó recebe a resposta         (relógio do nó)

desvio do vizinho em relação ao nó = ((t2 - t1) + (t3 - t4)) / 2
tempo de ida e volta na rede       = (t4 - t1) - (t3 - t2)
```

- O erro nunca passa da metade do tempo de ida e volta (atraso assimétrico é o pior caso).
- Entre as últimas 8 amostras de cada vizinho vale a de menor atraso (filtro do NTP).
- **Estratos:** a secretaria é a referência (estrato 0); o nó que aprende com ela tem
  estrato 1, e assim por diante. Um nó só aceita amostras de estrato menor que o seu,
  para a correção não voltar a si mesma. O vizinho informa a própria correção, então o
  desvio se propaga pela árvore.
- O instante `t3` é gravado depois de serializar a resposta, para que a demora de montar
  o JSON não entre na estimativa.
- O nó usa a hora da rede (`No.hoje()`, `Relogio.agora()`); `quando` e `em` dos eventos
  são só para exibição.

**Estado.** `GET /api/sincronizacao` traz `relogio`: `referencia`, `estrato`, `correcao_s`
e `erro_max_s`.

**Limite.** Sem contato com nenhum nó de estrato menor, o nó segue com a última correção
calculada, e o relógio da máquina vai se afastando devagar. Vizinhos de versão antiga, que
não informam a hora, são ignorados nessa estimativa.

## 2. Ordem das mudanças (Lamport)

Mudanças de conta (`usuario_alt`) e reservas (`reserva`) levam um contador `lc` dentro de
`dados`: ao criar, o nó usa `1 + maior lc que conhece`. Quem viu uma mudança sempre ordena
depois dela, mesmo com o relógio atrasado. Em empate (mudanças concorrentes), a unidade de
id maior vence e, nas contas, a desativação vence. `lc` inválido vale 0. O sistema ordena
de forma determinística, mas **não detecta concorrência**. Detalhes, garantias, limites e
testes em [relogio-de-lamport.md](relogio-de-lamport.md).

## 3. Autenticação entre nós (`assinatura.py`)

**Problema.** Sem autenticação, qualquer máquina que alcance a porta de um nó podia ler
todo o diário (casos e hashes de senha) pelo `/sync` e gravar eventos falsos pelo
`/sync/eventos`, por exemplo uma conta de gestão.

**Solução.** Com o segredo configurado, todo pedido de sincronização é assinado com
HMAC-SHA256:

- o pedido leva `X-Soro-Origem`, `X-Soro-Nonce` e `X-Soro-Assinatura`, que é o HMAC de
  (origem, nonce, caminho, corpo);
- o nó recusa assinatura errada, origem desconhecida e nonce repetido (reenvio de um
  pedido capturado). Os nonces vistos ficam em uma lista de tamanho fixo (20.000);
- a resposta leva `X-Soro-Assinatura` com o HMAC de (assinatura do pedido, corpo). Isso
  amarra a resposta àquele pedido e impede um intermediário de inventar eventos;
- a comparação é em tempo constante (`hmac.compare_digest`);
- não há prazo de validade por horário, de propósito: os relógios diferem, e é a própria
  troca de `/sync` que os acerta.

**Configuração.** O segredo vem da variável de ambiente `SORO_SEGREDO_REDE`, igual em todos
os nós.

- `python -m soro rede` e `python -m soro avaliar` geram um segredo aleatório para os nós
  que sobem.
- Ao subir nós em máquinas diferentes com `python -m soro no`, defina a variável. Sem ela,
  o nó imprime `[aviso] ... sincronização SEM autenticação` e segue aberto.
- `GET /api/sincronizacao` informa `autenticada: true/false`.

**Limites.** A assinatura garante **quem fala**, não sigilo: o tráfego continua em HTTP
puro, então entre máquinas diferentes use VPN ou TLS. Um nó autenticado é confiável: nada
impede que ele grave um evento legítimo na forma, mas indevido no conteúdo.

## 4. Reserva no encaminhamento

**Problema.** Dois postos sem soro podem mandar o paciente ao mesmo destino ao mesmo
tempo, cada um vendo o estoque de lá como estava na última sincronização.

**Solução.** O encaminhamento grava uma `reserva` (evento) no destino. Todo nó com os
mesmos eventos decide igual quais reservas cabem no saldo: elas entram na ordem de Lamport
até o saldo acabar. Estados:

- `confirmada`: cabe no saldo;
- `sem_saldo`: não coube; o posto de origem precisa indicar outro destino;
- `consumida`: o paciente foi atendido no destino (`reserva_usada` em `POST /api/casos`);
- `liberada`: alguém liberou antes de vencer (`POST /api/reservas/{id}/liberar`);
- `expirada`: passou de `reserva_validade_h` (12 h, na rede), pela hora da rede.

**API.** `GET /api/reservas` lista as que a unidade fez e as que guarda para outras; a
liberação só é permitida à unidade de origem ou à de destino.

**Idempotência.** O id da reserva é `res-<caso>`, então reenviar o mesmo caso não duplica a
reserva.

## 5. Pedido com o fornecedor fora do ar

Se o fornecedor direto não dá sinal há mais de `unidade_inativa_s` (60 s, na rede), o
pedido passa a aparecer para o fornecedor acima dele (campo `atendente` no pedido). Quando
o polo volta, o pedido volta a ele.

- O cálculo é feito a cada consulta (`atendente_do_pedido`), **sem evento novo**, então não
  há o que reconciliar quando o fornecedor reaparece.
- Quem nunca foi visto não é dado como caído: sem informação, vale o fornecedor normal.
- A remessa feita pelo fornecedor alternativo atende o pedido normalmente.

**Encaminhamento ao fornecedor de cima na criação do pedido.** Além disso, ao criar um pedido
(`No.pedir`), se o fornecedor direto falhou há pouco **para quem está pedindo** (a última
troca de sincronização com ele falhou há menos de 30 s e não houve sucesso depois,
`Sincronizador.vizinho_suspeito`), o pedido já nasce com `para` igual ao fornecedor de cima
(o "avô"). O servidor liga os dois: `ServidorNo` define `no.vizinho_suspeito` como o método do
sincronizador. As duas regras convivem:

- `atendente_do_pedido(unidade, para)` parte do fornecedor escolhido na criação e, se ele
  também parece fora do ar (sem notícia há mais de `unidade_inativa_s`), sobe para o
  próximo;
- um pedido criado para o fornecedor de cima **fica com ele**, mesmo que o fornecedor
  direto reapareça depois. Já um pedido criado para o direto volta a ele assim que
  reaparece, como descrito acima.

## 6. Custo da sincronização

- O **vetor de versões**, o total e o **resumo** (`/api/sincronizacao`) são atualizados por
  evento gravado (O(1)), sem reler o diário. O resumo é uma cadeia de hashes por origem.
- A **visão do estado** (estoque, casos, contas, reservas) é refeita só com os eventos novos
  (`No._visao`), em vez de reler o diário inteiro a cada consulta.
- Uma transação que falha no meio de `incorporar` não deixa lixo na memória.
- **Métricas de rede** em `/api/sincronizacao`: `bytes_enviados`, `bytes_recebidos` e `bytes`
  contam os corpos das mensagens de sincronização, inclusive de trocas que falharam no meio.
  As trocas rodam na thread do laço e nas requisições de `/api/sincronizar`, por isso as
  métricas ficam sob uma trava.

## 7. Configuração (`redes/amazonas.json`)

| Parâmetro | Valor | Uso |
|---|---|---|
| `unidade_inativa_s` | 60 | segundos sem sinal para considerar uma unidade fora do ar |
| `reserva_validade_h` | 12 | validade de uma reserva de ampolas |

Variável de ambiente: `SORO_SEGREDO_REDE` (ver seção 3).

## 8. Como testar

```
cd sistema
python -m pip install -r requirements.txt     # fastapi e uvicorn, para os testes HTTP
python -m unittest discover -s tests
```

Sem `uvicorn` instalado, os 5 testes HTTP dão `ModuleNotFoundError` e os outros 50 passam.
Resultado na branch `develop`, com as dependências: **63 testes, OK**.

| Classe de teste | Cobre |
|---|---|
| `TestRelogio` | estimativa do desvio, erro de até metade do ida e volta, menor atraso, estratos, referência, uso da hora da rede nas regras de data |
| `TestOrdemDeMudancas`, `TestChaveLamport`, `TestConvergenciaAleatoria` | Lamport (ver [relogio-de-lamport.md](relogio-de-lamport.md)) |
| `TestReservas` | dois postos com dado atrasado, quem viu a reserva não encaminha ao mesmo destino, consumo no atendimento, liberar e expirar, caso repetido |
| `TestPedidosComFornecedorFora` | pedido vai ao próximo fornecedor e volta; remessa alternativa atende o pedido |
| `TestEncaminhamentoAoAvo` | pedido nasce para o avô quando o pai está suspeito, convivência com a regra do relógio, suspeita do sincronizador, ligação no servidor, mensagem de login genérica para conta de outra unidade |
| `TestDiarioIncremental` | resumo e vetor sobrevivem a reabrir o banco, resumo muda a cada evento, transação que falha, visão incremental igual à refeita do zero |
| `TestHTTPAutenticado` | troca assinada e contagem de bytes, segredo errado ou ausente, pedido repetido, resposta com a hora, nó aprende o desvio pelo sync |

## 9. Limites conhecidos

- Sem VPN ou TLS, o conteúdo da sincronização trafega em claro entre máquinas.
- O segredo é um só para a rede: comprometer um nó compromete a rede.
- Sem contato com a referência, a hora da rede deriva devagar.
- Lamport ordena, mas não detecta concorrência (ver o documento próprio).
- Os nós precisam rodar a mesma versão das regras de ordem e de reserva, para decidir igual.
