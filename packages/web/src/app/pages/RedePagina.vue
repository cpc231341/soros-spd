<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'

import BaseBadge from '../components/BaseBadge.vue'
import BasePanel from '../components/BasePanel.vue'
import { useRede } from '../hooks/useRede'

const router = useRouter()

const {
  dados,
  rodada,
  consultadoEm,
  carregando,
  sincronizando,
  erroConsulta,
  erroRodada,
  atualizar,
  sincronizar,
} = useRede(() => router.replace({
  name: 'entrada',
  query: { motivo: 'sessao' },
}))

const ocupado = computed(() => carregando.value || sincronizando.value)
const origens = computed(() =>
  Object.entries(dados.value?.sincronizacao.vetor ?? {}),
)

function nomeUnidade(id: string) {
  return dados.value?.info.unidades[id]?.nome ?? id
}

function formatarIdade(segundos: number | null) {
  if (segundos === null) return 'Nenhuma registrada'

  const tempo = Math.max(0, Math.floor(segundos))

  if (tempo < 60) return `Há ${tempo} s`
  if (tempo < 3_600) return `Há ${Math.floor(tempo / 60)} min`
  if (tempo < 86_400) return `Há ${Math.floor(tempo / 3_600)} h`

  return `Há ${Math.floor(tempo / 86_400)} dia(s)`
}

onMounted(() => void atualizar())
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Rede e sincronização</h1>
        <p class="page-description">
          {{ dados?.info.nome ?? 'Acompanhe as trocas de eventos deste nó.' }}
        </p>
      </div>

      <div class="flex flex-wrap gap-2">
        <button
          type="button"
          class="button-secondary"
          :disabled="ocupado"
          @click="atualizar"
        >
          Atualizar dados
        </button>
        <button
          type="button"
          class="button-primary"
          :disabled="ocupado || !dados?.sincronizacao.vizinhos.length"
          @click="sincronizar"
        >
          {{ sincronizando ? 'Sincronizando…' : 'Sincronizar agora' }}
        </button>
      </div>
    </header>

    <p v-if="ocupado" role="status" class="text-sm text-muted">
      {{ sincronizando ? 'Aguardando a rodada com os vizinhos…' : 'Consultando o nó…' }}
    </p>

    <p v-if="erroConsulta" role="alert" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
      {{ erroConsulta }}
      <span v-if="dados"> A tela mostra os dados da última consulta concluída.</span>
    </p>

    <p v-if="erroRodada" class="rounded-lg bg-amber-50 p-4 text-sm text-amber-900">
      {{ erroRodada }}
    </p>

    <template v-if="dados">
      <section aria-label="Resumo do nó" class="rounded-xl bg-forest p-6 text-white">
        <dl class="grid grid-cols-2 gap-5 sm:grid-cols-4">
          <div>
            <dt class="text-sm text-emerald-100">Eventos conhecidos</dt>
            <dd class="mt-2 text-3xl font-semibold tabular-nums">
              {{ dados.sincronizacao.eventos }}
            </dd>
          </div>
          <div>
            <dt class="text-sm text-emerald-100">Vizinhos</dt>
            <dd class="mt-2 text-3xl font-semibold tabular-nums">
              {{ dados.sincronizacao.vizinhos.length }}
            </dd>
          </div>
          <div>
            <dt class="text-sm text-emerald-100">Trocas concluídas</dt>
            <dd class="mt-2 text-3xl font-semibold tabular-nums">
              {{ dados.sincronizacao.metricas.trocas_ok }}
            </dd>
          </div>
          <div>
            <dt class="text-sm text-emerald-100">Tentativas com falha</dt>
            <dd class="mt-2 text-3xl font-semibold tabular-nums">
              {{ dados.sincronizacao.metricas.trocas_falhas }}
            </dd>
          </div>
        </dl>

        <p v-if="consultadoEm" class="mt-4 text-xs text-emerald-100">
          Última consulta às {{ consultadoEm.toLocaleTimeString('pt-BR') }}.
          Os contadores de trocas correspondem à execução atual do nó.
        </p>
      </section>

      <BasePanel
        titulo="Nós vizinhos"
        descricao="Mostra a última tentativa iniciada por este nó e a idade da última troca bem-sucedida na hora da consulta."
      >
        <div
          v-if="dados.sincronizacao.vizinhos.length"
          class="table-container"
          tabindex="0"
          role="region"
          aria-label="Tabela de nós vizinhos"
        >
          <table class="data-table">
            <caption class="sr-only">Estado observado dos vizinhos</caption>
            <thead>
              <tr>
                <th scope="col">Unidade</th>
                <th scope="col">Última tentativa</th>
                <th scope="col">Última troca bem-sucedida</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="vizinho in dados.sincronizacao.vizinhos" :key="vizinho.id">
                <th scope="row">
                  <span class="font-semibold">{{ vizinho.nome }}</span>
                </th>
                <td>
                  <BaseBadge :tom="vizinho.erro
                    ? 'vermelho'
                    : vizinho.ultimo_ok_ha_s === null ? 'cinza' : 'verde'"
                  >
                    {{ vizinho.erro
                      ? 'Houve falha'
                      : vizinho.ultimo_ok_ha_s === null ? 'Sem troca registrada' : 'Concluída' }}
                  </BaseBadge>
                </td>
                <td>{{ formatarIdade(vizinho.ultimo_ok_ha_s) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty-state">Nenhum vizinho configurado para este nó.</p>
      </BasePanel>

      <BasePanel
        v-if="rodada"
        titulo="Última rodada manual"
        descricao="Resultado da solicitação mais recente feita nesta tela."
      >
        <ul v-if="Object.keys(rodada).length" class="divide-y divide-line">
          <li
            v-for="(ok, id) in rodada"
            :key="id"
            class="flex flex-wrap items-center justify-between gap-3 px-5 py-4"
          >
            <span class="text-sm font-medium">{{ nomeUnidade(id) }}</span>
            <BaseBadge :tom="ok ? 'verde' : 'vermelho'">
              {{ ok ? 'Troca concluída' : 'Falha na troca' }}
            </BaseBadge>
          </li>
        </ul>
        <p v-else class="empty-state">A rodada não tinha vizinhos para consultar.</p>
      </BasePanel>

      <BasePanel
        titulo="Vetor de versões"
        descricao="Para cada origem, mostra até qual sequência de eventos o nó recebeu sem lacunas."
      >
        <div
          v-if="origens.length"
          class="table-container"
          tabindex="0"
          role="region"
          aria-label="Tabela do vetor de versões"
        >
          <table class="data-table">
            <caption class="sr-only">Maior sequência conhecida por origem</caption>
            <thead>
              <tr>
                <th scope="col">Origem</th>
                <th scope="col">Maior sequência conhecida</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[id, sequencia] in origens" :key="id">
                <th scope="row">
                  <span class="font-semibold">{{ nomeUnidade(id) }}</span>
                  <span v-if="id === dados.info.id" class="ml-2 text-xs text-muted">
                    Nó local
                  </span>
                </th>
                <td class="tabular-nums">{{ sequencia }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty-state">O nó ainda não conhece eventos de nenhuma origem.</p>

        <details class="border-t border-line p-5 text-sm">
          <summary class="cursor-pointer font-medium text-forest">
            Ver resumo do diário
          </summary>
          <code class="mt-3 block wrap-break-word text-muted">
            {{ dados.sincronizacao.resumo }}
          </code>
        </details>
      </BasePanel>
    </template>
  </div>
</template>