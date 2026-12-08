"""Classes que o modelo reconhece e o que cada uma significa para quem foi picado.

Os códigos de agravo e de soro são os mesmos da rede AMpolo
(``sistema/redes/amazonas.json``), para a busca de soro usar a resposta direto.
A rede do Amazonas não guarda soro anticrotálico; para cascavel a busca mostra
as unidades de referência com qualquer soro, e a equipe decide.
"""

CLASSES = {
    "botropico": {
        "nome": "Jararaca (Bothrops)",
        "popular": "jararaca, jararacuçu, surucucurana, comboia",
        "soro": "Antibotrópico (SAB) ou antibotrópico-laquético (SABL)",
        "agravo": "botropico",
        "peconhento": True,
    },
    "laquetico": {
        "nome": "Surucucu-pico-de-jaca (Lachesis)",
        "popular": "surucucu, surucucu-pico-de-jaca",
        "soro": "Antibotrópico-laquético (SABL)",
        "agravo": "laquetico",
        "peconhento": True,
    },
    "crotalico": {
        "nome": "Cascavel (Crotalus)",
        "popular": "cascavel, boicininga",
        "soro": "Anticrotálico (SAC) ou antibotrópico-crotálico (SABC)",
        "agravo": None,
        "peconhento": True,
    },
    "elapidico": {
        "nome": "Coral-verdadeira (Micrurus)",
        "popular": "coral, cobra-coral",
        "soro": "Antielapídico (SAEl)",
        "agravo": "elapidico",
        "peconhento": True,
    },
    "escorpionico": {
        "nome": "Escorpião (Tityus)",
        "popular": "escorpião, lacrau",
        "soro": "Antiescorpiônico (SAEsc), só nos casos moderados e graves",
        "agravo": "escorpionico",
        "peconhento": True,
    },
    "nao_peconhenta": {
        "nome": "Cobra provavelmente não peçonhenta",
        "popular": "jiboia, caninana, cobra-cipó, falsa-coral",
        "soro": "Em geral não precisa de soro, mas só a equipe de saúde pode confirmar",
        "agravo": None,
        "peconhento": False,
    },
}

ORDEM = list(CLASSES)
