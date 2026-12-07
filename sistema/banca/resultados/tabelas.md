### ambiente

| Item | Valor |
|---|---|
| Sistema operacional | Windows-11-10.0.26300-SP0 |
| Processador | Intel(R) Core(TM) Ultra 5 125H |
| Núcleos lógicos | 18 |
| Memória (GB) | 15.4 |
| Python dos nós | 3.12.10 |
| FastAPI / uvicorn | 0.115.12 / 0.34.2 |
| Nós da rede | 8 |
| Intervalo de sincronização no avaliar (s) | 0.5 |
| Endereços | 127.0.0.1, todos os nós na mesma máquina |

### E1

| Execução | Casos aceitos | Tempo até todos iguais (s) |
|---|---|---|
| 1 | 30/30 | 0.51 |
| 2 | 30/30 | 0.47 |
| 3 | 30/30 | 0.34 |
| 4 | 30/30 | 0.43 |
| 5 | 30/30 | 0.24 |
| **média** |  | 0.40 |
| mínimo |  | 0.24 |
| máximo |  | 0.51 |

### E2

| Execução | Casos | Tempo até todos iguais (s) |
|---|---|---|
| 1 | 160 | 0.96 |
| 2 | 160 | 1.09 |
| 3 | 160 | 0.58 |
| 4 | 160 | 0.58 |
| 5 | 160 | 1.13 |
| **média** |  | 0.87 |
| mínimo |  | 0.58 |
| máximo |  | 1.13 |

### E3

| Execução | Casos distintos enviados | Casos em cada nó | Nenhum perdido ou duplicado |
|---|---|---|---|
| 1 | 200 | [200] | sim |
| 2 | 200 | [200] | sim |
| 3 | 200 | [200] | sim |
| 4 | 200 | [200] | sim |
| 5 | 200 | [200] | sim |

### E4

| Execução | A conta fecha em todos os nós | Mesmos números em todos | Convergência (s) |
|---|---|---|---|
| 1 | sim | sim | 0.49 |
| 2 | sim | sim | 0.24 |
| 3 | sim | sim | 1.21 |
| 4 | sim | sim | 0.34 |
| 5 | sim | sim | 0.23 |

### E4_conta

| Soro | Estoque | Trânsito | Divergências | Soma | Entradas | Dispensas | Perdas | Entradas-dispensas-perdas |
|---|---|---|---|---|---|---|---|---|
| SAB | 84 | 0 | 3 | 87 | 102 | 14 | 1 | 87 |
| SAEsc | 12 | 6 | 0 | 18 | 20 | 0 | 2 | 18 |

### E5

| Processos | Tempo (s) | Speedup | Eficiência |
|---|---|---|---|
| 1 | 4.33 | 1.00 | 1.00 |
| 2 | 2.58 | 1.65 | 0.82 |
| 4 | 2.36 | 1.82 | 0.45 |
| 8 | 2.44 | 1.75 | 0.22 |
| 16 | 2.98 | 1.47 | 0.09 |

### E6

| Topologia | Pedido nasce para | Pedido na FVS (s) | Remessa no posto (s) | Recebido (s) | Ampolas no posto |
|---|---|---|---|---|---|
| original | fvs | não chegou | não chegou | não chegou | 0 |
| com contingência (posto tem a FVS como vizinha) | fvs | 2.58 | 4.71 | 4.72 | 10 |
| com contingência (posto tem a FVS como vizinha) | fvs | 2.63 | 4.65 | 4.66 | 10 |
| com contingência (posto tem a FVS como vizinha) | fvs | 2.59 | 4.74 | 4.74 | 10 |

### E7

| Erro dos relógios | Repetições | Lamport acerta | Hora de parede acerta |
|---|---|---|---|
| ±5 s | 100 | 100/100 | 58/100 (58%) |
| ±60 s | 100 | 100/100 | 60/100 (60%) |
| ±3600 s | 100 | 100/100 | 49/100 (49%) |

### E8

| Clientes | Chamadas | Erros | Latência média (ms) | p95 (ms) | Vazão (req/s) |
|---|---|---|---|---|---|
| 1 | 20 | 0 | 11.0 | 18.6 | 90.5 |
| 10 | 200 | 0 | 7.2 | 16.6 | 1056.5 |
| 50 | 1000 | 0 | 24.1 | 37.7 | 1942.1 |