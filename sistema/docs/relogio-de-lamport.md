# Relógio lógico de Lamport no diário de eventos

Este documento descreve como o sistema ordena mudanças feitas em nós diferentes sem
depender da hora das máquinas. O código está em `soro/no.py`; os testes, em
`tests/test_sistema.py` (`TestOrdemDeMudancas`, `TestChaveLamport` e
`TestConvergenciaAleatoria`).

## 1. Dois "relógios" diferentes

O projeto tem duas coisas chamadas de relógio. Elas resolvem problemas diferentes e não
devem ser confundidas:

| | Relógio da rede (`soro/relogio.py`) | Relógio de Lamport (`lc`, em `soro/no.py`) |
|---|---|---|
| Tipo | físico: estima a **hora** | lógico: um **contador**, sem relação com hora |
| Pergunta que responde | "Que dia e hora são, para a rede?" | "Qual mudança veio depois da outra?" |
| Técnica | Cristian/NTP: usa os tempos do `POST /sync` para estimar o desvio do relógio local em relação à secretaria | Lamport (1978): cada evento leva `1 + maior lc conhecido` |
| Usado em | validade de lote, "data futura", vigência de alerta, idade da informação, prazo de reserva | ordem das mudanças de conta e das reservas |
| Erro típico | estimativa com erro de até metade do tempo de ida e volta | nenhum; mas só dá ordem, não dá hora |

Resumindo: o relógio da rede diz **quando**; o de Lamport diz **em que ordem**. Um relógio
de máquina atrasado ou adiantado atrapalha o primeiro (por isso ele é corrigido) e não
afeta o segundo.

## 2. Problema que o Lamport resolve

Cada nó grava eventos no seu próprio diário e os troca com os vizinhos por sincronização
(gossip). Algumas decisões dependem de qual mudança foi a última:

- uma conta foi desativada pela secretaria e reativada por um posto: qual vale?
- duas reservas disputam as últimas ampolas de um destino: qual cabe primeiro?

Ordenar pela hora gravada no evento falha, porque os relógios das máquinas não batem. Um
posto com o relógio 1 h atrasado reativaria a conta com uma hora "anterior" à da
desativação que ele acabou de ver, e a reativação perderia. O Lamport garante o contrário:
**quem viu uma mudança sempre ordena depois dela**.

## 3. Como funciona

1. Cada evento que precisa de ordem (`usuario_alt` e `reserva`) leva um campo `lc` dentro
   de `dados`.
2. Ao criar um evento, o nó calcula `lc = 1 + maior lc que conhece` (`No.proximo_lc`). O
   "maior lc que conhece" (`_lc_max`) é atualizado a cada evento aplicado à visão, tanto os
   próprios quanto os recebidos por sincronização.
3. A ordem entre eventos é a chave `(lc, unidade, id)` (`chave_lamport`). Para mudanças de
   conta, a chave é `(lc, é-desativação, unidade, id)` (`ordem_alteracao`).
4. A visão de contas aplica as mudanças nessa ordem e a última vence em cada campo
   (`_montar_contas`). As reservas entram no saldo do destino nessa ordem, até o saldo
   acabar (`estados_reservas`).

Exemplo (o caso do posto com relógio atrasado):

```
fvs      desativa ana         lc = 1   hora 10:00
posto    sincroniza e vê lc 1
posto    reativa ana          lc = 2   hora 09:00   (relógio do posto 1 h atrasado)
```

Pela hora, a desativação (10:00) venceria. Pelo `lc`, a reativação (2 > 1) vence, que é o
resultado causalmente correto.

## 4. Formato dos dados

O `lc` fica **dentro de `dados`** dos eventos que precisam dele. A tabela `eventos` do
diário não mudou: `(origem, seq, tipo, chave, dados, quando)`. Consequências:

- bancos antigos continuam válidos; eventos sem `lc` valem 0 e ficam antes de todos;
- o `resumo()` e a sincronização não dependem do Lamport;
- só `usuario_alt` e `reserva` carregam `lc`. Os demais eventos (movimentos de estoque,
  casos, remessas) não precisam de ordem entre nós, porque cada estoque tem um único
  escritor e os saldos são somas.

## 5. Regras de desempate e validação

**Empate de `lc`.** Dois eventos com o mesmo `lc` são concorrentes: nenhum viu o outro.
Todos os nós têm de decidir igual, então o desempate é determinístico, mas arbitrário:

- reservas: pela unidade (ordem alfabética do id) e depois pelo id do evento;
- contas: a **desativação vence**. Assim a decisão de bloquear uma conta não é desfeita
  por acaso do nome da unidade que reativou. Se não houver desativação no empate, vale a
  unidade e depois o id.

**`lc` inválido.** `lc_de` trata como 0 qualquer `lc` que não seja inteiro, seja booleano,
negativo ou maior que `LC_MAXIMO` (10¹²). A regra não depende do estado do nó (por isso o
limite é absoluto, e não "relativo ao meu contador"): se dependesse, nós diferentes
decidiriam diferente e deixariam de convergir. Sem essa validação, um nó com defeito poderia
gravar `lc = 10**30` e empurrar o contador de toda a rede para sempre.

## 6. O que é garantido

- **Causalidade**: se um nó viu a mudança A antes de criar B, então `lc(A) < lc(B)` e A é
  ordenada antes de B em todos os nós.
- **Ordem total e igual em todos os nós**: com o mesmo conjunto de eventos, todos chegam
  ao mesmo estado de contas e reservas, qualquer que seja a ordem de chegada.
- **Persistência**: o contador é refeito do diário ao abrir o nó, e não recomeça de 1.

## 7. Limites (o que o sistema não faz)

- **Não detecta concorrência.** O contrário da garantia não vale: `lc(A) < lc(B)` não prova
  que A veio antes de B; podem ser concorrentes. O sistema só ordena os concorrentes de
  forma determinística. Detectar concorrência exigiria vetores de versão guardados em cada
  evento. O vetor de versões do diário (`{origem: maior seq}`) serve para a sincronização
  (saber o que enviar) e não registra o que quem criou o evento já tinha visto.
- **O desempate é arbitrário.** Em empate, a unidade de id alfabeticamente maior vence
  (exceto a regra da desativação nas contas).
- **Só os eventos com `lc` participam.** O contador avança ao ver eventos que o carregam;
  não é um Lamport sobre todo o diário.
- **Vale para nós confiáveis.** A assinatura HMAC (`assinatura.py`) garante que quem fala é
  um nó da rede, mas um nó autenticado ainda pode gravar um `lc` válido e alto (até
  `LC_MAXIMO`) para ganhar disputas.
- **Todos os nós precisam da mesma versão** das regras de ordem, ou a decisão deixa de ser
  igual em todos.

## 8. Testes

| Teste | O que prova |
|---|---|
| `test_mudanca_posterior_vence_mesmo_com_relogio_de_parede_atrasado` | quem viu a mudança ordena depois, mesmo com a hora de parede anterior |
| `test_relogios_invertidos_nos_dois_nos_o_resultado_causal_vence` | idem com relógios invertidos nos dois nós, e a senha nova converge |
| `test_o_lc_se_propaga_por_no_intermediario` | o `lc` chega por um nó intermediário, sem contato direto |
| `test_o_contador_de_lamport_continua_depois_de_reabrir_o_no` | o contador é refeito do diário |
| `test_evento_antigo_sem_lc_vem_antes_dos_que_tem_lc` | compatibilidade com eventos antigos |
| `test_mudancas_concorrentes_convergem_para_o_mesmo_resultado` | concorrentes têm `lc` igual e convergem |
| `test_concorrentes_dao_o_mesmo_resultado_nas_duas_direcoes_da_troca` | a direção da troca não muda o resultado |
| `test_a_ordem_de_chegada_dos_eventos_nao_muda_o_estado` | dois nós recebendo os eventos em ordem oposta chegam ao mesmo estado |
| `test_em_empate_a_desativacao_vence_...` | a desativação vence em empate, qualquer que seja o nome da unidade |
| `test_lc_invalido_vale_zero_e_nao_empurra_o_contador` e `test_lc_no_limite_e_aceito` | validação do `lc` |
| `TestChaveLamport` | a chave de ordem, isolada |
| `TestConvergenciaAleatoria` | 12 execuções com 4 nós, operações e trocas aleatórias (semente fixa): contas, resumo e reservas iguais no fim |

Os testes foram verificados por mutação: ordenar pela hora de parede, restringir o `lc` à
própria unidade, tratar evento sem `lc` como o maior, inverter o desempate, manter o
contador só em memória, remover o desempate e remover a validação do `lc`. Cada mutação
faz pelo menos um teste falhar.

## 9. Como defender

- **"Por que não usar a hora?"** Os relógios das máquinas não batem; ordenar por hora pode
  fazer uma mudança posterior perder. O Lamport usa um contador que só depende do que o nó
  já viu.
- **"Isso detecta conflitos?"** Não. Ordena de forma determinística. Detectar exigiria
  vetores de versão em cada evento.
- **"Por que o `lc` não é uma coluna do diário?"** O diário é genérico e a ordem só
  importa para dois tipos de evento. Manter o `lc` em `dados` preserva os bancos
  existentes e o `resumo()`, sem afetar a sincronização.
- **"O relógio da rede e o Lamport são a mesma coisa?"** Não: o primeiro estima a hora; o
  segundo dá a ordem (ver seção 1).

## Referências

- Lamport, L. *Time, Clocks, and the Ordering of Events in a Distributed System*.
  Communications of the ACM, 21(7), 1978.
- Cristian, F. *Probabilistic clock synchronization*. Distributed Computing, 3(3), 1989
  (usado em `relogio.py`).
