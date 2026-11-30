<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import BasePanel from '../components/BasePanel.vue'
import { useAutenticacao } from '../hooks/useAuthentication'
import { useRemessas } from '../hooks/useRemessas'
import {
  remessasService,
  type PedidoApi,
  type RemessaApi,
} from '../../service/remessas'

const router = useRouter()
const { usuario, permissoes } = useAutenticacao()
const podeMovimentar = computed(() => permissoes.value.includes('estoque'))
const podeEnviar = computed(() => permissoes.value.includes('enviar'))

const {
  catalogo,
  dados,
  carregando,
  salvando,
  erroConsulta,
  erroOperacao,
  carregar,
  executar,
} = useRemessas(() => router.replace({
  name: 'entrada',
  query: { motivo: 'sessao' },
}))

const acao = ref<'pedir' | 'enviar' | 'receber' | null>(null)
const pedidoSelecionado = ref<PedidoApi | null>(null)
const remessaSelecionada = ref<RemessaApi | null>(null)
const formulario = reactive({
  soro: '',
  destino: '',
  qtd: '' as number | '',
})

const ocupado = computed(() => carregando.value || salvando.value)
const bloqueado = computed(() => ocupado.value || Boolean(erroConsulta.value))

const tituloFormulario = computed(() => ({
  pedir: 'Solicitar reposição',
  enviar: 'Enviar remessa',
  receber: 'Confirmar recebimento',
}[acao.value ?? 'pedir']))

const diferenca = computed(() => {
  const remessa = remessaSelecionada.value
  const qtd = formulario.qtd

  if (!remessa || typeof qtd !== 'number' || !Number.isInteger(qtd)
    || qtd < 0 || qtd > remessa.qtd) {
    return null
  }

  return remessa.qtd - qtd
})

function nomeUnidade(id: string) {
  return catalogo.value?.unidades[id]?.nome ?? id
}

function nomeSoro(id: string) {
  return catalogo.value?.soros[id] ?? id
}

function abrir(
  tipo: 'pedir' | 'enviar' | 'receber',
  pedido: PedidoApi | null = null,
  remessa: RemessaApi | null = null,
) {
  erroOperacao.value = ''
  pedidoSelecionado.value = pedido
  remessaSelecionada.value = remessa
  formulario.destino = pedido?.unidade ?? ''
  formulario.soro = pedido?.soro ?? ''
  formulario.qtd = pedido?.qtd ?? ''
  acao.value = tipo
}

async function confirmar() {
  const qtd = formulario.qtd
  if (bloqueado.value || typeof qtd !== 'number' || !Number.isInteger(qtd)) return

  let concluido = false

  if (acao.value === 'pedir' && podeMovimentar.value && catalogo.value?.pai && qtd > 0) {
    concluido = await executar(
      () => remessasService.pedir(formulario.soro, qtd),
      () => 'Pedido de reposição registrado.',
    )
  }

  if (acao.value === 'enviar' && podeEnviar.value && qtd > 0) {
    concluido = await executar(
      () => remessasService.enviar({
        destino: formulario.destino,
        soro: formulario.soro,
        qtd,
        pedido: pedidoSelecionado.value?.id,
      }),
      () => 'Envio da remessa registrado.',
    )
  }

  const remessa = remessaSelecionada.value
  if (acao.value === 'receber' && podeMovimentar.value && remessa && diferenca.value !== null) {
    concluido = await executar(
      () => remessasService.receber(remessa.id, qtd),
      (resposta) => resposta.divergencia
        ? `Recebimento confirmado. Divergência de ${resposta.divergencia} ampola(s) registrada.`
        : 'Recebimento confirmado.',
    )
  }

  if (concluido) acao.value = null
}

onMounted(() => void carregar())
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Pedidos e remessas</h1>
        <p class="page-description">{{ usuario?.unidade_nome }}</p>
      </div>

      <div class="flex flex-wrap gap-2">
        <button type="button" class="button-secondary" :disabled="ocupado" @click="carregar">
          Atualizar lista
        </button>
        <button
          v-if="catalogo?.pai && podeMovimentar"
          type="button"
          class="button-secondary"
          :disabled="bloqueado"
          @click="abrir('pedir')"
        >
          Solicitar reposição
        </button>
        <button
          v-if="catalogo?.abastece.length && podeEnviar"
          type="button"
          class="button-primary"
          :disabled="bloqueado"
          @click="abrir('enviar')"
        >
          Nova remessa
        </button>
      </div>
    </header>

    <p v-if="carregando" role="status" class="text-sm text-muted">
      Consultando pedidos e remessas…
    </p>

    <p v-if="erroConsulta" role="status" class="rounded-lg bg-amber-50 p-4 text-sm text-amber-900">
      {{ erroConsulta }}
      <span v-if="dados">A lista exibe os dados da última consulta concluída.</span>
    </p>

    <BasePanel v-if="acao && catalogo" :titulo="tituloFormulario">
      <form class="space-y-4 px-5 pb-6" @submit.prevent="confirmar">
        <p v-if="erroOperacao" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
          {{ erroOperacao }}
        </p>

        <fieldset :disabled="bloqueado" class="grid gap-4 sm:grid-cols-2">
          <legend class="sr-only">Dados da operação</legend>

          <p v-if="acao === 'pedir' && catalogo.pai" class="text-sm text-forest sm:col-span-2">
            Fornecedor: {{ nomeUnidade(catalogo.pai) }}
          </p>

          <p v-if="pedidoSelecionado" class="text-sm text-forest sm:col-span-2">
            Pedido {{ pedidoSelecionado.id }} · {{ nomeUnidade(pedidoSelecionado.unidade) }}
            · {{ nomeSoro(pedidoSelecionado.soro) }} · {{ pedidoSelecionado.qtd }} ampolas
          </p>

          <p v-if="acao === 'receber' && remessaSelecionada" class="text-sm text-forest sm:col-span-2">
            Remessa {{ remessaSelecionada.id }} · {{ nomeSoro(remessaSelecionada.soro) }}
            · {{ remessaSelecionada.qtd }} ampolas enviadas
          </p>

          <label v-if="acao === 'enviar' && !pedidoSelecionado">
            <span class="field-label">Unidade de destino</span>
            <select v-model="formulario.destino" class="field" required>
              <option value="" disabled>Selecione o destino</option>
              <option v-for="id in catalogo.abastece" :key="id" :value="id">
                {{ nomeUnidade(id) }}
              </option>
            </select>
          </label>

          <label v-if="acao !== 'receber' && !pedidoSelecionado">
            <span class="field-label">Tipo de soro</span>
            <select v-model="formulario.soro" class="field" required>
              <option value="" disabled>Selecione o soro</option>
              <option v-for="(nome, id) in catalogo.soros" :key="id" :value="id">
                {{ nome }}
              </option>
            </select>
          </label>

          <label v-if="!pedidoSelecionado">
            <span class="field-label">
              {{ acao === 'receber' ? 'Ampolas recebidas' : 'Quantidade de ampolas' }}
            </span>
            <input
              v-model.number="formulario.qtd"
              type="number"
              :min="acao === 'receber' ? 0 : 1"
              :max="acao === 'receber' ? remessaSelecionada?.qtd : undefined"
              step="1"
              class="field"
              required
            />
          </label>

          <p v-if="diferenca" class="text-sm text-amber-900 sm:col-span-2">
            {{ diferenca }} ampola(s) a menos que o enviado. A diferença será registrada.
          </p>

          <div class="flex flex-wrap gap-2 sm:col-span-2">
            <button type="submit" class="button-primary">
              {{ salvando ? 'Confirmando…' : tituloFormulario }}
            </button>
            <button type="button" class="button-secondary" @click="acao = null">
              Cancelar
            </button>
          </div>
        </fieldset>
      </form>
    </BasePanel>

    <template v-if="dados">
      <div class="grid gap-6 xl:grid-cols-2">
        <BasePanel titulo="Remessas a receber">
          <ul v-if="dados.chegando.length" class="divide-y divide-line">
            <li v-for="item in dados.chegando" :key="item.id" class="space-y-2 p-5">
              <p class="font-semibold">De {{ nomeUnidade(item.origem) }}</p>
              <p class="text-sm text-muted">
                {{ nomeSoro(item.soro) }} · {{ item.qtd }} ampolas · {{ item.id }}
              </p>
              <button
                v-if="podeMovimentar"
                type="button"
                class="button-secondary"
                :disabled="bloqueado"
                @click="abrir('receber', null, item)"
              >
                Conferir recebimento
              </button>
            </li>
          </ul>
          <p v-else class="empty-state">Nenhuma remessa pendente para esta unidade.</p>
        </BasePanel>

        <BasePanel titulo="Remessas enviadas" descricao="Aguardando confirmação do destino.">
          <ul v-if="dados.enviadas.length" class="divide-y divide-line">
            <li v-for="item in dados.enviadas" :key="item.id" class="p-5">
              <p class="font-semibold">Para {{ nomeUnidade(item.destino) }}</p>
              <p class="mt-2 text-sm text-muted">
                {{ nomeSoro(item.soro) }} · {{ item.qtd }} ampolas · {{ item.id }}
              </p>
            </li>
          </ul>
          <p v-else class="empty-state">Nenhum envio pendente de confirmação.</p>
        </BasePanel>

        <BasePanel titulo="Pedidos recebidos">
          <ul v-if="dados.pedidos_recebidos.length" class="divide-y divide-line">
            <li v-for="item in dados.pedidos_recebidos" :key="item.id" class="space-y-2 p-5">
              <p class="font-semibold">{{ nomeUnidade(item.unidade) }}</p>
              <p class="text-sm text-muted">
                {{ nomeSoro(item.soro) }} · {{ item.qtd }} ampolas · {{ item.id }}
              </p>
              <button
                v-if="podeEnviar"
                type="button"
                class="button-secondary"
                :disabled="bloqueado"
                @click="abrir('enviar', item)"
              >
                Preparar remessa
              </button>
            </li>
          </ul>
          <p v-else class="empty-state">Nenhum pedido recebido em aberto.</p>
        </BasePanel>

        <BasePanel titulo="Meus pedidos">
          <ul v-if="dados.meus_pedidos.length" class="divide-y divide-line">
            <li v-for="item in dados.meus_pedidos" :key="item.id" class="p-5">
              <p class="font-semibold">Para {{ nomeUnidade(item.para) }}</p>
              <p class="mt-2 text-sm text-muted">
                {{ nomeSoro(item.soro) }} · {{ item.qtd }} ampolas · {{ item.id }}
              </p>
            </li>
          </ul>
          <p v-else class="empty-state">Nenhum pedido de reposição em aberto.</p>
        </BasePanel>
      </div>
    </template>
  </div>
</template>