# Fui picado

Módulo da plataforma AMpolo para a pessoa picada, ou para quem está com ela. Ela tira uma foto do
animal, o modelo indica a espécie provável e o soro correspondente, e a página mostra as unidades
com esse soro em estoque, ordenadas pelo tempo de viagem. Os dados de estoque vêm da rede AMpolo.

A lista de unidades vem ordenada da mais próxima para a mais distante, sem tempo nem distância
na tela, porque essas medidas seriam imprecisas. O botão de cada unidade abre o caminho no Google
Maps.

O módulo roda separado da aplicação da equipe. Ele só consulta a rota pública
`/api/onde-tem-soro` de um nó da rede.

## Classes

| Classe | Animal | Soro |
|---|---|---|
| `botropico` | Jararaca e parentes (*Bothrops*) | SAB ou SABL |
| `laquetico` | Surucucu-pico-de-jaca (*Lachesis*) | SABL |
| `crotalico` | Cascavel (*Crotalus durissus*) | SAC ou SABC |
| `elapidico` | Coral-verdadeira (*Micrurus*) | SAEl |
| `escorpionico` | Escorpião (*Tityus*) | SAEsc |
| `nao_peconhenta` | Jiboia, caninana, cobra-cipó, falsa-coral | Em geral nenhum |

As falsas-corais (*Oxyrhopus*, *Anilius*) estão entre as não peçonhentas de propósito. O erro
mais perigoso é dizer que uma coral verdadeira é falsa, e o modelo precisa ver as duas para
aprender a diferença.

## Como rodar

```bash
python3 -m venv .venv
.venv/bin/pip install torch torchvision fastapi "uvicorn[standard]" pillow python-multipart matplotlib
python3 coletar.py               # lista as observações no iNaturalist e baixa as fotos
.venv/bin/python treinar.py      # treina e grava modelo/modelo.pt e modelo/metricas.json
.venv/bin/python treinar.py --progresso progresso.jsonl   # também grava cada lote e época
.venv/bin/python app.py          # http://127.0.0.1:8100
```

Para a busca de soro funcionar, a rede AMpolo precisa estar no ar (`python -m soro rede`). O
endereço do nó consultado vem de `AMPOLO_URL`, e o padrão é `http://127.0.0.1:8000`.

## Dados

As fotos vêm de observações do iNaturalist com grau de pesquisa e licença CC0, CC-BY ou CC-BY-NC.
O arquivo `dados/fotos.csv` guarda o autor e a licença de cada foto. A divisão em treino (60%),
validação (20%) e teste (20%) é feita por observação, para que fotos do mesmo animal não fiquem ao
mesmo tempo no treino e no teste.

## Modelo

É uma ConvNeXt-Tiny pré-treinada na ImageNet e ajustada inteira com as fotos coletadas, por até 30
épocas. O treino para antes se a acurácia balanceada da validação passar 6 épocas sem melhorar, e
volta para os pesos da melhor época. Depois do treino, o script:

1. ajusta a temperatura das probabilidades na validação, para que a confiança mostrada corresponda à
   taxa real de acerto;
2. escolhe na validação um limite de confiança abaixo do qual a página avisa que não deu para ter
   certeza;
3. mede no teste a acurácia, a revocação de cada classe e quantos animais peçonhentos foram
   classificados como não peçonhentos.

Os números ficam em `modelo/metricas.json` e a matriz de confusão em `modelo/confusao.png`.

## Resultado do treino atual

5.253 fotos: 3.122 para treino, 1.057 para validação e 1.074 para teste. O treino parou na época
11, sem melhora desde a época 5, e ficaram os pesos da época 5.

| Medida no teste | Valor |
|---|---|
| Acurácia | 89,5% |
| Acurácia balanceada | 89,6% |
| Respostas acima do limite de confiança (85%) | 78,8% das fotos, com 96,2% de acerto |
| Peçonhento dito não peçonhento | 36 de 869 fotos (4,1%), 8 delas acima do limite |
| Coral verdadeira dita não peçonhenta | 15 de 198 fotos |

As confusões mais comuns são jararaca com cascavel e coral verdadeira com falsa-coral.

## Créditos

Foto de fundo (`web/floresta.jpg`): Jay, [Flickr](https://www.flickr.com/photos/jaybock/20583529848/),
licença [CC BY 2.0](https://creativecommons.org/licenses/by/2.0).

## Limites

A foto ajuda a equipe, mas não decide o tratamento. O soro é escolhido pelos sinais do paciente, e
a página nunca diz para esperar ou deixar de ir à unidade. As fotos do iNaturalist são, na maioria,
tiradas de perto e com boa luz, então uma foto tremida, à noite ou de longe acerta menos do que o
teste mostra.
