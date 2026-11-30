import { createRouter, createWebHashHistory } from 'vue-router'

import { useAutenticacao } from '../hooks/useAuthentication'

export const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL),

  scrollBehavior() {
    return { top: 0 }
  },

  routes: [
    {
      path: '/entrada',
      name: 'entrada',
      component: () => import('../pages/EntradaPagina.vue'),
      meta: {
        titulo: 'Entrar',
      },
    },
    {
      path: '/',
      component: () => import('../layout/GestaoLayout.vue'),
      meta: {
        exigeAutenticacao: true,
      },
      children: [
        {
          path: '',
          redirect: '/painel',
        },
        {
          path: 'painel',
          name: 'painel',
          component: () => import('../pages/PainelPagina.vue'),
          meta: {
            titulo: 'Visão geral',
          },
        },
        {
          path: 'estoque',
          name: 'estoque',
          component: () => import('../pages/EstoquePagina.vue'),
          meta: { titulo: 'Estoque' },
        },
        {
          path: 'atendimentos',
          name: 'atendimentos',
          component: () => import('../pages/AtendimentosPagina.vue'),
          meta: { titulo: 'Atendimentos' },
        },
        {
          path: 'remessas',
          name: 'remessas',
          component: () => import('../pages/RemessasPagina.vue'),
          meta: { titulo: 'Pedidos e remessas' },
        },
        {
          path: 'equipe',
          name: 'equipe',
          component: () => import('../pages/EquipePagina.vue'),
          meta: { titulo: 'Equipe e acessos' },
        },
        {
          path: 'rede',
          name: 'rede',
          component: () => import('../pages/RedePagina.vue'),
          meta: { titulo: 'Rede e sincronização' },
        },
        {
          path: 'painel-polo',
          name: 'painel-polo',
          component: () => import('../pages/PainelPoloPagina.vue'),
          meta: { titulo: 'Painel do Polo' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/entrada',
    },
  ],
})

router.beforeEach(async (to) => {
  if (!to.meta.exigeAutenticacao) {
    return true
  }

  const { atualizarSessao } = useAutenticacao()

  try {
    const sessao = await atualizarSessao()

    if (!sessao.usuario) {
      return {
        name: 'entrada',
        query: {
          motivo: 'sessao',
        },
      }
    }

    if (
      to.name === 'painel' &&
      sessao.usuario.tipo === 'coordenador' &&
      sessao.pode.includes('paineis')
    ) {
      return { name: 'painel-polo' }
    }

    return true
  } catch {
    return {
      name: 'entrada',
      query: {
        motivo: 'conexao',
      },
    }
  }
})

router.afterEach((to) => {
  document.title = `${String(to.meta.titulo ?? 'Gestão')} | AMpolo`
})