<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import BaseBadge from '../components/BaseBadge.vue'
import BasePanel from '../components/BasePanel.vue'
import { useAtendimentos } from '../hooks/useAtendimentos'
import { useAutenticacao } from '../hooks/useAuthentication'
import type { Gravidade } from '../../service/atendimentos'

const { usuario, permissoes } = useAutenticacao()
const podeRegistrar = computed(() => permissoes.value.includes('atender'))

const {
  catalogo,
  historico,
  envioPendente,
  resultado,
  carregando,
  salvando,
  erroConsulta,
  erroRegistro,
  carregar,
  registrar,
} = useAtendimentos(usuario.value?.unidade ?? '')

const formulario = reactive({
  agravo: '',
  gravidade: '' as Gravidade | '',
  ampolas: '' as number | '',
  data: '',
})

const erroFormulario = ref('')

async function inicializar() {
  await carregar()
  formulario.data ||= catalogo.value?.hoje ?? ''
}

async function enviar() {
  erroFormulario.value = ''

  if (envioPendente.value) {
    if (await registrar(envioPendente.value)) limparFormulario()
    return
  }

  const { agravo, gravidade, ampolas, data } = formulario

  if (
    !agravo || !gravidade || !data ||
    typeof ampolas !== 'number' ||
    !Number.isInteger(ampolas) || ampolas < 0
  ) {
    erroFormulario.value =
      'Preencha todos os campos e informe uma quantidade inteira de ampolas, maior ou igual a zero.'
    return
  }

  if (await registrar({ agravo, gravidade, ampolas, data })) {
    limparFormulario()
  }
}

function limparFormulario() {
  Object.assign(formulario, {
    agravo: '',
    gravidade: '',
    ampolas: '',
    data: catalogo.value?.hoje ?? '',
  })
}

function nomeUnidade(id: string) {
  return catalogo.value?.unidades[id]?.nome ?? id
}

onMounted(inicializar)
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Atendimentos</h1>
        <p class="page-description">{{ usuario?.unidade_nome }}</p>
      </div>

      <button
        type="button"
        class="button-secondary"
        :disabled="carregando || salvando"
        @click="inicializar"
      >
        Atualizar histórico
      </button>
    </header>

    <p v-if="carregando" role="status" class="text-sm text-muted">
      Consultando atendimentos da unidade…
    </p>

    <p
      v-if="erroConsulta"
      role="alert"
      class="rounded-lg bg-red-50 p-4 text-sm text-red-800"
    >
      {{ erroConsulta }} O histórico pode estar desatualizado.
    </p>

    <section
      v-if="resultado && !resultado.atendido"
      role="status"
      class="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
    >
      <p class="font-semibold">Caso registrado sem baixa de estoque</p>
      <p class="mt-1">A unidade não tinha saldo suficiente para o registro informado.</p>
      <p v-if="resultado.encaminhado_para" class="mt-2">
        Unidade indicada pelo sistema: {{ nomeUnidade(resultado.encaminhado_para) }}.
      </p>
    </section>

    <BasePanel
      v-if="podeRegistrar && catalogo"
      titulo="Registrar atendimento"
      descricao="Preencha os dados do caso sem identificar o paciente."
    >
      <form class="px-5 pb-6 sm:px-6" @submit.prevent="enviar">
        <p v-if="erroFormulario" role="alert" class="mb-4 text-sm text-red-800">
          {{ erroFormulario }}
        </p>

        <p v-if="erroRegistro" class="mb-4 rounded-lg bg-red-50 p-4 text-sm text-red-800">
          {{ erroRegistro }}
        </p>

        <fieldset
          :disabled="salvando || Boolean(envioPendente)"
          class="grid gap-4 sm:grid-cols-2"
        >
          <legend class="sr-only">Dados do atendimento</legend>

          <label>
            <span class="field-label">Tipo de acidente</span>
            <select v-model="formulario.agravo" class="field" required>
              <option value="" disabled>Selecione</option>
              <option v-for="(agravo, codigo) in catalogo.agravos" :key="codigo" :value="codigo">
                {{ agravo.nome }}
              </option>
            </select>
          </label>

          <label>
            <span class="field-label">Gravidade registrada</span>
            <select v-model="formulario.gravidade" class="field" required>
              <option value="" disabled>Selecione</option>
              <option value="leve">Leve</option>
              <option value="moderado">Moderada</option>
              <option value="grave">Grave</option>
            </select>
          </label>

          <label>
            <span class="field-label">Data do atendimento</span>
            <input v-model="formulario.data" type="date" :max="catalogo.hoje" class="field" required />
          </label>

          <label>
            <span class="field-label">Ampolas informadas</span>
            <input v-model.number="formulario.ampolas" type="number" min="0" step="1" class="field" required />
            <span class="mt-1 block text-xs text-muted">Informe 0 se não houve aplicação.</span>
          </label>
        </fieldset>

        <button type="submit" class="button-primary mt-5" :disabled="salvando || carregando">
          {{ salvando ? 'Registrando…' : envioPendente ? 'Tentar novamente' : 'Registrar atendimento' }}
        </button>
      </form>
    </BasePanel>

    <BasePanel titulo="Histórico da unidade" descricao="Até 200 registros.">
      <div
        v-if="historico.length"
        class="table-container"
        tabindex="0"
        role="region"
        aria-label="Tabela de atendimentos"
      >
        <table class="data-table">
          <caption class="sr-only">Atendimentos registrados na unidade</caption>
          <thead>
            <tr>
              <th scope="col">Data</th>
              <th scope="col">Tipo de acidente</th>
              <th scope="col">Gravidade</th>
              <th scope="col">Soro</th>
              <th scope="col">Ampolas baixadas</th>
              <th scope="col">Resultado</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in historico" :key="item.id">
              <td>
                <time :datetime="item.data">{{ item.data.split('-').reverse().join('/') }}</time>
              </td>
              <th scope="row">{{ catalogo?.agravos[item.agravo]?.nome ?? item.agravo }}</th>
              <td class="capitalize">{{ item.gravidade }}</td>
              <td>{{ item.soro ? (catalogo?.soros[item.soro] ?? item.soro) : '—' }}</td>
              <td class="tabular-nums">{{ item.ampolas }}</td>
              <td>
                <BaseBadge :tom="!item.atendido ? 'amarelo' : item.ampolas ? 'verde' : 'cinza'">
                  {{ !item.atendido ? 'Saldo insuficiente' : item.ampolas ? 'Baixa registrada' : 'Sem aplicação' }}
                </BaseBadge>
                <p v-if="item.encaminhado_para" class="mt-1 text-xs text-muted">
                  Unidade indicada: {{ nomeUnidade(item.encaminhado_para) }}
                </p>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <p v-else-if="catalogo && !carregando && !erroConsulta" class="empty-state">
        Nenhum atendimento registrado nesta unidade.
      </p>
    </BasePanel>
  </div>
</template>