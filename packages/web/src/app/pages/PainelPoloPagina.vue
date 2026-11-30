<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'

import BaseBadge from '../components/BaseBadge.vue'
import BasePanel from '../components/BasePanel.vue'
import { useAutenticacao } from '../hooks/useAuthentication'
import { usePainelPolo } from '../hooks/usePainelPolo'

const router = useRouter()
const { usuario, permissoes } = useAutenticacao()

const podeConsultar = computed(() =>
  usuario.value?.tipo === 'coordenador' && permissoes.value.includes('paineis'),
)

const {
  dados,
  consultadoEm,
  carregando,
  erro,
  unidadeSelecionada,
  somenteComSugestao,
  sugestoesFiltradas,
  carregar,
} = usePainelPolo(() => router.replace({
  name: 'entrada',
  query: { motivo: 'sessao' },
}))

const destinos = computed(() =>
  (dados.value?.painel.unidades ?? []).filter(
    (unidade) => unidade.unidade !== dados.value?.info.id,
  ),
)

interface LinhaEstoquePolo {
  id: string
  nome: string
  idade: number | null
  soro: string | null
  saldo: number | null
}

const linhasEstoque = computed(() =>
  (dados.value?.painel.unidades ?? []).flatMap<LinhaEstoquePolo>((unidade) => {
    const linha = {
      id: unidade.unidade,
      nome: unidade.nome,
      idade: unidade.atualizado_ha_s,
    }

    if (unidade.atualizado_ha_s === null || !unidade.soros.length) {
      return [{ ...linha, soro: null, saldo: null }]
    }

    return unidade.soros.map((soro) => ({
      ...linha,
      soro: soro.soro,
      saldo: soro.estoque,
    }))
  }),
)

function nomeSoro(codigo: string) {
  return dados.value?.info.soros[codigo] ?? codigo
}

function formatarIdade(segundos: number | null) {
  if (segundos === null) return 'Sem contato'
  if (segundos < 60) return 'Menos de 1 min'
  if (segundos < 3_600) return `Há ${Math.floor(segundos / 60)} min`
  if (segundos < 86_400) return `Há ${Math.floor(segundos / 3_600)} h`
  return `Há ${Math.floor(segundos / 86_400)} dia(s)`
}

onMounted(() => {
  if (podeConsultar.value) void carregar()
})
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Painel do Polo</h1>
        <p class="page-description">{{ usuario?.unidade_nome }}</p>
      </div>

      <button
        v-if="podeConsultar"
        type="button"
        class="button-secondary"
        :disabled="carregando"
        @click="carregar"
      >
        {{ carregando ? 'Consultando…' : 'Atualizar dados' }}
      </button>
    </header>

    <p v-if="!podeConsultar" class="panel p-5 text-sm text-muted">
      Esta visão está disponível para a coordenação do polo.
    </p>

    <template v-else>
      <p v-if="carregando" role="status" class="text-sm text-muted">
        Consultando estoque e sugestões de reposição…
      </p>

      <p v-if="erro" role="alert" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
        {{ erro }}
        <span v-if="dados"> A tela mostra os dados da última consulta concluída.</span>
      </p>

      <template v-if="dados">
        <div class="rounded-xl bg-forest p-5 text-white">
          <p class="font-semibold">Planeje a reposição das unidades abastecidas</p>
          <p class="mt-2 text-sm leading-6 text-emerald-50">
            As sugestões usam os dados conhecidos pelo polo. Confira a idade das
            informações antes de preparar o envio.
          </p>
          <p v-if="consultadoEm" class="mt-3 text-xs text-emerald-100">
            Consulta às {{ consultadoEm.toLocaleTimeString('pt-BR') }}.
          </p>
        </div>

        <BasePanel
          titulo="Sugestões de reposição"
          descricao="Quantidades em ampolas, por destino e tipo de soro."
        >
          <template #acoes>
            <div class="flex flex-wrap items-end gap-4">
              <label>
                <span class="field-label">Unidade de destino</span>
                <select v-model="unidadeSelecionada" class="field">
                  <option value="">Todas as unidades</option>
                  <option
                    v-for="unidade in destinos"
                    :key="unidade.unidade"
                    :value="unidade.unidade"
                  >
                    {{ unidade.nome }}
                  </option>
                </select>
              </label>

              <label class="flex min-h-10 items-center gap-2 text-sm text-ink">
                <input v-model="somenteComSugestao" type="checkbox" class="accent-river" />
                Somente com envio sugerido
              </label>
            </div>
          </template>

          <p v-if="!sugestoesFiltradas.length" class="empty-state">
            {{
              dados.sugestoes.length
                ? 'Nenhuma sugestão corresponde aos filtros.'
                : 'Não há metas de reposição configuradas para as unidades abastecidas.'
            }}
          </p>

          <div
            v-else
            class="table-container"
            tabindex="0"
            role="region"
            aria-label="Tabela de sugestões de reposição"
          >
            <table class="data-table">
              <caption class="sr-only">Estoque, meta e reposição sugerida por soro</caption>
              <thead>
                <tr>
                  <th scope="col">Destino e soro</th>
                  <th scope="col">Disponíveis</th>
                  <th scope="col">A caminho</th>
                  <th scope="col">Meta</th>
                  <th scope="col">Envio sugerido</th>
                  <th scope="col">Último contato</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in sugestoesFiltradas" :key="`${item.unidade}:${item.soro}`">
                  <th scope="row">
                    <span class="block font-semibold">{{ item.nome }}</span>
                    <span class="text-xs text-muted">{{ nomeSoro(item.soro) }}</span>
                  </th>
                  <td class="tabular-nums">
                    {{ item.atualizado_ha_s === null ? '—' : item.tem }}
                  </td>
                  <td class="tabular-nums">{{ item.a_caminho }}</td>
                  <td class="tabular-nums">{{ item.alvo }}</td>
                  <td>
                    <span v-if="item.atualizado_ha_s === null" class="text-muted">
                      Aguardando dados
                    </span>
                    <template v-else>
                      <BaseBadge :tom="item.sugestao > 0 ? 'verde' : 'cinza'">
                        {{ item.sugestao > 0 ? `${item.sugestao} amp.` : 'Sem envio sugerido' }}
                      </BaseBadge>
                      <p class="mt-1 text-xs text-muted">{{ item.motivo }}</p>
                    </template>
                  </td>
                  <td>{{ formatarIdade(item.atualizado_ha_s) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </BasePanel>

        <BasePanel titulo="Estoque por unidade e soro">
          <p v-if="!linhasEstoque.length" class="empty-state">
            Nenhuma unidade disponível para consulta.
          </p>
          <div
            v-else
            class="table-container"
            tabindex="0"
            role="region"
            aria-label="Tabela de estoque das unidades"
          >
            <table class="data-table">
              <caption class="sr-only">Saldo disponível e idade dos dados por unidade</caption>
              <thead>
                <tr>
                  <th scope="col">Unidade</th>
                  <th scope="col">Soro</th>
                  <th scope="col">Ampolas disponíveis</th>
                  <th scope="col">Último contato</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="linha in linhasEstoque" :key="`${linha.id}:${linha.soro ?? ''}`">
                  <th scope="row">
                    <span class="font-semibold">{{ linha.nome }}</span>
                    <span v-if="linha.id === dados.info.id" class="ml-2 text-xs text-muted">
                      Polo local
                    </span>
                  </th>
                  <td>
                    {{
                      linha.soro
                        ? nomeSoro(linha.soro)
                        : linha.idade === null ? 'Dados indisponíveis' : 'Sem soros listados'
                    }}
                  </td>
                  <td class="tabular-nums">{{ linha.saldo ?? '—' }}</td>
                  <td>{{ linha.id === dados.info.id ? 'Nó local' : formatarIdade(linha.idade) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </BasePanel>
      </template>
    </template>
  </div>
</template>