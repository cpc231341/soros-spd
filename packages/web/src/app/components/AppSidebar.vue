<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import { useAutenticacao } from '../hooks/useAuthentication'
import { computed } from 'vue'

const route = useRoute()

const itens = [
  {
    nome: 'Visão geral',
    rota: '/painel',
    icone: 'grade'
  },
  { 
    nome: 'Estoque',
    rota: '/estoque',
    icone: 'caixa',
  },
  { 
    nome: 'Atendimentos', 
    rota: '/atendimentos', 
    icone: 'prancheta' 
  },
  { 
    nome: 'Pedidos e remessas', 
    rota: '/remessas', 
    icone: 'caminhao' 
  },
  { 
    nome: 'Equipe e acessos', 
    rota: '/equipe', 
    icone: 'equipe' 
  },
  { 
    nome: 'Rede e sincronização', 
    rota: '/rede', 
    icone: 'rede' 
  },
  
]

const { usuario, permissoes } = useAutenticacao()

const exibePainelPolo = computed(() =>
  usuario.value?.tipo === 'coordenador' && permissoes.value.includes('paineis'),
)

const rotaInicial = computed(() =>
  exibePainelPolo.value ? '/painel-polo' : '/painel',
)

const itensVisiveis = computed(() =>
  itens.map((item) =>
    item.rota === '/painel' && exibePainelPolo.value
      ? { ...item, nome: 'Painel do Polo', rota: rotaInicial.value }
      : item,
  ),
)
</script>

<template>
  <aside
    class="sidebar border-b border-white/10 bg-forest p-5 text-white
           lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-64
           lg:flex-col lg:overflow-y-auto lg:border-r
           lg:border-b-0 lg:p-6"
  >
    <RouterLink
      :to="rotaInicial"
      class="flex items-center gap-3 rounded-lg"
      aria-label="AMpolo — visão geral"
    >
      <span
        aria-hidden="true"
        class="flex size-11 shrink-0 items-end justify-center
               gap-1 rounded-xl border border-white/15 bg-white/10 p-3"
      >
        <span class="h-3 w-1 rounded-full bg-white"></span>
        <span class="h-5 w-1 rounded-full bg-white"></span>
        <span class="h-4 w-1 rounded-full bg-white"></span>
      </span>

      <span>
        <span class="block text-xl font-bold tracking-tight text-white">
          AMpolo
        </span>

        <span class="mt-0.5 block text-xs text-emerald-100">
          Rede de distribuição
        </span>
      </span>
    </RouterLink>

    <nav aria-label="Navegação principal" class="mt-7 lg:mt-11">
      <p class="mb-3 px-3 text-xs font-medium text-emerald-100">
        Área da equipe
      </p>

      <div class="flex gap-2 overflow-x-auto py-1 lg:flex-col">
        <RouterLink
          v-for="item in itensVisiveis"
          :key="item.rota"
          :to="item.rota"
          class="nav-item flex min-h-12 shrink-0 items-center
                 gap-3 rounded-lg px-3 py-3 text-sm font-medium"
          :class="
            route.path === item.rota
              ? 'bg-mist text-forest hover:bg-white'
              : 'text-emerald-50 hover:bg-white/10 hover:text-white'
          "
        >
          <svg
            aria-hidden="true"
            class="size-4.75 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <g v-if="item.icone === 'grade'">
              <rect x="3" y="3" width="7" height="7" rx="1.5" />
              <rect x="14" y="3" width="7" height="7" rx="1.5" />
              <rect x="3" y="14" width="7" height="7" rx="1.5" />
              <rect x="14" y="14" width="7" height="7" rx="1.5" />
            </g>

            <g v-else-if="item.icone === 'caixa'">
              <path d="m12 3 9 4.5v9L12 21l-9-4.5v-9L12 3Z" />
              <path d="m3 7.5 9 4.5 9-4.5M12 12v9" />
            </g>

            <g v-else-if="item.icone === 'prancheta'">
              <path d="M9 5H6a2 2 0 0 0-2 2v13h16V7a2 2 0 0 0-2-2h-3" />
              <rect x="9" y="3" width="6" height="4" rx="1" />
              <path d="M8 11h8m-8 4h6" />
            </g>

            <g v-else-if="item.icone === 'caminhao'">
              <path d="M3 6h12v11H3zM15 10h3l3 3v4h-6" />
              <circle cx="7" cy="18" r="2" />
              <circle cx="18" cy="18" r="2" />
            </g>

            <g v-else-if="item.icone === 'equipe'">
              <circle cx="9" cy="8" r="3" />
              <path d="M3 20v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2" />
              <path d="M16 5a3 3 0 0 1 0 6m2 3a4 4 0 0 1 3 4v2" />
            </g>

            <g v-else-if="item.icone === 'rede'">
              <rect x="9" y="3" width="6" height="5" rx="1" />
              <rect x="3" y="16" width="6" height="5" rx="1" />
              <rect x="15" y="16" width="6" height="5" rx="1" />
              <path d="M12 8v4M6 16v-4h12v4" />
            </g>
          </svg>

          {{ item.nome }}

          <span
            v-if="route.path === item.rota"
            aria-hidden="true"
            class="ml-auto size-1.5 rounded-full bg-river"
          ></span>
        </RouterLink>
      </div>
    </nav>

    <div class="mt-auto hidden pt-8 lg:block">
      <div class="border-t border-white/15 pt-5">
        <p class="text-sm font-semibold text-white">
          Logística de soros
        </p>

        <p class="mt-2 text-xs leading-6 text-emerald-100">
          Acompanhamento de estoques e distribuição
          entre unidades de saúde.
        </p>
      </div>
    </div>
  </aside>
</template>