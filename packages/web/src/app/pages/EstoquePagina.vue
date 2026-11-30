<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import BaseBadge from '../components/BaseBadge.vue'
import BasePanel from '../components/BasePanel.vue'
import { useAutenticacao } from '../hooks/useAuthentication'
import { useEstoque } from '../hooks/useEstoque'
import type { PerdaEstoque } from '../../domains/estoque/types'

const router = useRouter()
const { usuario, permissoes } = useAutenticacao()

const {
  estoque,
  soros,
  carregando,
  salvando,
  erroConsulta,
  erroMovimentacao,
  erroConsultaNotificado,
  erroMovimentacaoNotificado,
  totalDisponivel,
  totalEmTransito,
  carregar,
  registrarEntrada,
  registrarPerda,
} = useEstoque(async () => {
  await router.replace({ name: 'entrada', query: { motivo: 'sessao' } })
})

const podeMovimentar = computed(() => permissoes.value.includes('estoque'))
const formulario = ref<'entrada' | 'baixa' | null>(null)
const busca = ref('')

const entrada = reactive({ soro: '', lote: '', validade: '', qtd: '' })
const baixa = reactive({
  lote: '',
  qtd: '',
  motivo: 'perda' as PerdaEstoque['motivo'],
})

const lotes = computed(() => estoque.value?.lotes ?? [])
const saldoLoteSelecionado = computed(
  () => lotes.value.find((lote) => lote.lote === baixa.lote)?.qtd ?? 0,
)

function normalizar(texto: string) {
  return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
}

function nomeSoro(codigo: string) {
  return soros.value[codigo] ?? codigo
}

const lotesFiltrados = computed(() => {
  const termo = normalizar(busca.value.trim())

  return lotes.value.filter((lote) =>
    normalizar(`${lote.lote} ${lote.soro} ${nomeSoro(lote.soro)}`).includes(termo),
  )
})

function abrirFormulario(tipo: 'entrada' | 'baixa') {
  erroMovimentacao.value = ''
  formulario.value = tipo
}

async function enviarEntrada() {
  const lote = entrada.lote.trim()
  const qtd = Number(entrada.qtd)

  if (!lote || !Number.isInteger(qtd) || qtd < 1) {
    erroMovimentacaoNotificado.value = false
    erroMovimentacao.value = 'Informe o lote e uma quantidade inteira maior que zero.'
    return
  }

  if (await registrarEntrada({ ...entrada, lote, qtd })) {
    Object.assign(entrada, { soro: '', lote: '', validade: '', qtd: '' })
    formulario.value = null
  }
}

async function enviarBaixa() {
  const qtd = Number(baixa.qtd)

  if (!Number.isInteger(qtd) || qtd < 1 || qtd > saldoLoteSelecionado.value) {
    erroMovimentacaoNotificado.value = false
    erroMovimentacao.value = 'Informe uma quantidade dentro do saldo do lote.'
    return
  }

  if (await registrarPerda({ ...baixa, qtd })) {
    Object.assign(baixa, { lote: '', qtd: '', motivo: 'perda' })
    formulario.value = null
  }
}

onMounted(()=>carregar())
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Estoque da unidade</h1>
        <p class="page-description">{{ usuario?.unidade_nome }}</p>
      </div>

      <div class="flex flex-wrap gap-2">
        <button
          type="button"
          class="button-secondary"
          :disabled="carregando || salvando"
          @click="carregar(true)"
        >
          Atualizar saldo
        </button>

        <template v-if="podeMovimentar && estoque && !erroConsulta">
          <button
            type="button"
            class="button-secondary"
            :disabled="!lotes.length || salvando || carregando"
            :aria-expanded="formulario === 'baixa'"
            @click="abrirFormulario('baixa')"
          >
            Registrar perda ou descarte
          </button>

          <button
            type="button"
            class="button-primary"
            :disabled="estoque.livre <= 0 || salvando || carregando"
            :aria-expanded="formulario === 'entrada'"
            @click="abrirFormulario('entrada')"
          >
            Registrar entrada
          </button>
        </template>
      </div>
    </header>

    <p v-if="carregando" role="status" class="text-sm text-muted">
      Consultando o estoque da unidade…
    </p>

    <p v-if="erroConsulta" :role="erroConsultaNotificado ? undefined : 'alert'" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
      {{ erroConsulta }}
      <span v-if="estoque">Os saldos exibidos são da última consulta bem-sucedida.</span>
      Use “Atualizar saldo” para tentar novamente.
    </p>

    <template v-if="estoque">
      <dl class="grid grid-cols-2 gap-5 rounded-xl bg-forest p-6 text-white lg:grid-cols-4">
        <div>
          <dt class="text-sm text-emerald-100">Ampolas disponíveis</dt>
          <dd class="mt-2 text-3xl font-semibold tabular-nums">{{ totalDisponivel }}</dd>
        </div>
        <div>
          <dt class="text-sm text-emerald-100">Estoque físico</dt>
          <dd class="mt-2 text-3xl font-semibold tabular-nums">{{ estoque.total }}</dd>
        </div>
        <div>
          <dt class="text-sm text-emerald-100">Ampolas a caminho</dt>
          <dd class="mt-2 text-3xl font-semibold tabular-nums">{{ totalEmTransito }}</dd>
        </div>
        <div>
          <dt class="text-sm text-emerald-100">Espaço livre</dt>
          <dd class="mt-2 text-3xl font-semibold tabular-nums">{{ estoque.livre }}</dd>
          <dd class="mt-1 text-xs text-emerald-100">
            Capacidade de {{ estoque.capacidade }} ampolas
          </dd>
        </div>
      </dl>

      <BasePanel
        v-if="formulario && podeMovimentar"
        :titulo="formulario === 'entrada' ? 'Entrada de estoque' : 'Perda ou descarte'"
      >
        <p v-if="erroMovimentacao" :role="erroMovimentacaoNotificado ? undefined : 'alert'" class="mx-5 mb-4 rounded-lg bg-red-50 p-4 text-sm text-red-800">
          {{ erroMovimentacao }}
        </p>

        <form
          class="px-5 pb-6 sm:px-6"
          :aria-busy="salvando"
          @submit.prevent="formulario === 'entrada' ? enviarEntrada() : enviarBaixa()"
        >
          <fieldset
            :disabled="salvando || carregando || Boolean(erroConsulta)"
            class="grid gap-4 sm:grid-cols-2"
          >
            <legend class="sr-only">Dados da movimentação</legend>

            <template v-if="formulario === 'entrada'">
              <label>
                <span class="field-label">Tipo de soro</span>
                <select v-model="entrada.soro" class="field" required>
                  <option value="" disabled>Selecione o soro</option>
                  <option v-for="(nome, codigo) in soros" :key="codigo" :value="codigo">
                    {{ nome }}
                  </option>
                </select>
              </label>

              <label>
                <span class="field-label">Número do lote</span>
                <input v-model="entrada.lote" class="field" required />
              </label>

              <label>
                <span class="field-label">Validade</span>
                <input v-model="entrada.validade" type="date" class="field" required />
              </label>

              <label>
                <span class="field-label">Quantidade de ampolas</span>
                <input
                  v-model="entrada.qtd"
                  type="number"
                  min="1"
                  step="1"
                  :max="estoque.livre"
                  class="field"
                  required
                />
              </label>
            </template>

            <template v-else>
              <label>
                <span class="field-label">Lote</span>
                <select v-model="baixa.lote" class="field" required>
                  <option value="" disabled>Selecione o lote</option>
                  <option v-for="lote in lotes" :key="lote.lote" :value="lote.lote">
                    {{ lote.lote }} — {{ nomeSoro(lote.soro) }} ({{ lote.qtd }} amp.)
                  </option>
                </select>
              </label>

              <label>
                <span class="field-label">Motivo</span>
                <select v-model="baixa.motivo" class="field">
                  <option value="perda">Perda</option>
                  <option value="descarte">Descarte</option>
                </select>
              </label>

              <label>
                <span class="field-label">Quantidade de ampolas</span>
                <input
                  v-model="baixa.qtd"
                  type="number"
                  min="1"
                  step="1"
                  :max="saldoLoteSelecionado"
                  class="field"
                  required
                />
              </label>
            </template>

            <div class="flex flex-wrap gap-3 sm:col-span-2">
              <button type="submit" class="button-primary">
                {{
                  salvando ? 'Registrando…'
                    : formulario === 'entrada' ? 'Confirmar entrada' : 'Confirmar baixa'
                }}
              </button>
              <button type="button" class="button-secondary" @click="formulario = null">
                Cancelar
              </button>
            </div>
          </fieldset>
        </form>
      </BasePanel>

      <BasePanel
        titulo="Lotes da unidade"
        descricao="Os lotes aparecem em ordem de validade. Lotes vencidos ocupam espaço, mas não estão disponíveis para uso."
      >
        <template #acoes>
          <label>
            <span class="field-label">Buscar lote ou soro</span>
            <input v-model="busca" type="search" class="field" />
          </label>
        </template>

        <div class="table-container">
          <table class="data-table">
            <caption class="sr-only">Lotes, saldos e validades do estoque local</caption>
            <thead>
              <tr>
                <th scope="col">Lote</th>
                <th scope="col">Soro</th>
                <th scope="col">Ampolas</th>
                <th scope="col">Validade</th>
                <th scope="col">Situação</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="lote in lotesFiltrados" :key="lote.lote">
                <th scope="row">
                  <span class="font-semibold">{{ lote.lote }}</span>
                </th>
                <td>{{ nomeSoro(lote.soro) }}</td>
                <td class="tabular-nums">{{ lote.qtd }}</td>
                <td>
                  <time :datetime="lote.validade">
                    {{ lote.validade.split('-').reverse().join('/') }}
                  </time>
                </td>
                <td>
                  <BaseBadge :tom="lote.vencido ? 'vermelho' : 'verde'">
                    {{ lote.vencido ? 'Vencido' : 'Disponível' }}
                  </BaseBadge>
                </td>
              </tr>

              <tr v-if="!lotesFiltrados.length">
                <td colspan="5" class="empty-state">
                  {{ lotes.length ? 'Nenhum lote corresponde à busca.' : 'Nenhum lote com saldo na unidade.' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </BasePanel>
    </template>
  </div>
</template>
