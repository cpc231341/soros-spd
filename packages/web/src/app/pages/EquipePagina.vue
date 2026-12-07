<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import BaseBadge from '../components/BaseBadge.vue'
import BasePanel from '../components/BasePanel.vue'
import BaseDropdown from '../components/BaseDropdown.vue'
import { useAutenticacao } from '../hooks/useAuthentication'
import { useEquipe } from '../hooks/useEquipe'
import type { TipoUsuario, UsuarioAutenticado } from '../../domains/auth/types'

const router = useRouter()
const { usuario, sessao, permissoes } = useAutenticacao()
const podeAdministrar = computed(() => permissoes.value.includes('usuarios'))

const {
  contas,
  rede,
  carregando,
  salvando,
  loginEmAlteracao,
  erroConsulta,
  erroCadastro,
  cadastroIncerto,
  carregar,
  cadastrar,
  alterarSituacao,
} = useEquipe(() => router.replace({
  name: 'entrada',
  query: { motivo: 'sessao' },
}))

const formularioAberto = ref(false)
const botaoCadastro = ref<HTMLButtonElement | null>(null)
const campoNome = ref<HTMLInputElement | null>(null)
const busca = ref('')
const erroFormulario = ref('')

const formulario = reactive({
  nome: '',
  login: '',
  tipo: '' as TipoUsuario | '',
  unidade: '',
  senha: '',
  confirmacao: '',
})

const perfis: TipoUsuario[] = ['profissional', 'coordenador', 'gestor']

const unidadesGeridas = computed(() => {
  const catalogo = rede.value
  return new Set(catalogo ? [catalogo.id, ...catalogo.abastece] : [])
})

const perfisPermitidos = computed(() =>
  usuario.value?.tipo === 'gestor'
    ? perfis
    : perfis.filter((tipo) => tipo === 'profissional'),
)

const unidadesPermitidas = computed(() => {
  const catalogo = rede.value
  const tipo = formulario.tipo
  const niveis = tipo ? sessao.value?.tipos[tipo]?.niveis : undefined

  if (!catalogo || !niveis) return []


  return Object.entries(catalogo.unidades)
    .filter(([id, unidade]) =>
      niveis.includes(unidade.nivel)
      && (usuario.value?.tipo === 'gestor' || unidadesGeridas.value.has(id)),
    )
    .map(([id, unidade]) => ({ id, nome: unidade.nome }))
    .sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'))
})

const opcoesPerfil = computed(() =>
  perfisPermitidos.value.map((tipo) => ({
    valor: tipo,
    rotulo: sessao.value?.tipos[tipo]?.nome ?? tipo,
  })),
)

const opcoesUnidade = computed(() =>
  unidadesPermitidas.value.map((unidade) => ({
    valor: unidade.id,
    rotulo: unidade.nome,
  })),
)

function normalizar(texto: string) {
  return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
}

const contasFiltradas = computed(() => {
  const termo = normalizar(busca.value.trim())

  return contas.value.filter((conta) =>
    normalizar(
      `${conta.nome} ${conta.login} ${conta.unidade_nome} ${conta.tipo_nome}`,
    ).includes(termo),
  )
})

function podeAlterarSituacao(conta: UsuarioAutenticado) {
  const autor = usuario.value
  if (!autor || !podeAdministrar.value || autor.login === conta.login) return false

  return autor.tipo === 'gestor' || (
    autor.tipo === 'coordenador'
    && conta.tipo === 'profissional'
    && unidadesGeridas.value.has(conta.unidade)
  )
}

async function solicitarAlteracao(conta: UsuarioAutenticado) {
  if (!podeAlterarSituacao(conta)) return
  if (conta.ativo && !window.confirm(`Desativar a conta de ${conta.nome} (${conta.login})?`)) return

  await alterarSituacao(conta.login, !conta.ativo)
}

async function abrirCadastro() {
  erroFormulario.value = ''
  erroCadastro.value = ''
  formularioAberto.value = true

  await nextTick()
  campoNome.value?.focus()
}

async function fecharCadastro() {
  formularioAberto.value = false
  erroFormulario.value = ''
  erroCadastro.value = ''
  Object.assign(formulario, {
    nome: '',
    login: '',
    tipo: '',
    unidade: '',
    senha: '',
    confirmacao: '',
  })

  await nextTick()
  botaoCadastro.value?.focus()
}

async function enviar() {
  if (!podeAdministrar.value || cadastroIncerto.value) return

  erroFormulario.value = ''
  const nome = formulario.nome.trim()
  const login = formulario.login.trim().toLowerCase()
  const { tipo, unidade, senha, confirmacao } = formulario

  if (!nome || !/^[a-z0-9._@-]{3,64}$/.test(login)) {
    erroFormulario.value =
      'Informe o nome e um usuário de 3 a 64 caracteres, sem espaços ou acentos.'
    return
  }

  if (!tipo || !perfisPermitidos.value.includes(tipo)
    || !unidadesPermitidas.value.some((item) => item.id === unidade)) {
    erroFormulario.value = 'Selecione um perfil e uma unidade compatíveis.'
    return
  }

  if (senha.length < 8 || senha !== confirmacao) {
    erroFormulario.value = 'Use pelo menos oito caracteres e confirme a mesma senha.'
    return
  }

  if (await cadastrar({ nome, login, tipo, unidade, senha })) {
    busca.value = ''
    await fecharCadastro()
  } else {
    formulario.senha = ''
    formulario.confirmacao = ''
  }
}

onMounted(() => {
  if (podeAdministrar.value) void carregar()
})
</script>

<template>
  <div class="space-y-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="page-title">Equipe e acessos</h1>
        <p class="page-description">
          Consulte e cadastre contas nas unidades que você administra.
        </p>
      </div>

      <div v-if="podeAdministrar" class="flex flex-wrap gap-2">
        <button
          type="button"
          class="button-secondary"
          :disabled="carregando || salvando || !!loginEmAlteracao"
          @click="carregar"
        >
          Atualizar lista
        </button>
        <button
          ref="botaoCadastro"
          type="button"
          class="button-primary"
          :aria-expanded="formularioAberto"
          :disabled="!rede || carregando || salvando || !!loginEmAlteracao || cadastroIncerto"
          @click="abrirCadastro"
        >
          Nova conta
        </button>
      </div>
    </header>

    <p v-if="!podeAdministrar" class="panel p-5 text-sm text-muted">
      Seu perfil não administra contas da equipe.
    </p>

    <template v-else>
      <p v-if="carregando" role="status" class="text-sm text-muted">
        Consultando as contas…
      </p>

      <p v-if="erroConsulta" role="alert" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
        {{ erroConsulta }} Use “Atualizar lista” para tentar novamente.
      </p>

      <BasePanel
        v-if="formularioAberto"
        class="overflow-visible"
        titulo="Cadastrar conta"
        descricao="A pessoa deve entrar pelo nó da unidade selecionada."
      >
        <form class="space-y-4 px-5 pb-6 sm:px-6" @submit.prevent="enviar">
          <p v-if="erroFormulario" role="alert" class="text-sm text-red-800">
            {{ erroFormulario }}
          </p>
          <p v-if="erroCadastro" class="rounded-lg bg-red-50 p-4 text-sm text-red-800">
            {{ erroCadastro }}
          </p>

          <fieldset :disabled="salvando || carregando || !!loginEmAlteracao" class="grid gap-4 sm:grid-cols-2">
            <legend class="sr-only">Dados da nova conta</legend>

            <label>
              <span class="field-label">Nome completo</span>
              <input ref="campoNome" v-model.trim="formulario.nome" class="field" required />
            </label>

            <label>
              <span class="field-label">Usuário</span>
              <input
                v-model.trim="formulario.login"
                class="field"
                autocomplete="off"
                autocapitalize="none"
                :spellcheck="false"
                minlength="3"
                maxlength="64"
                required
              />
            </label>

            <BaseDropdown
              v-model="formulario.tipo"
              rotulo="Perfil"
              placeholder="Selecione o perfil"
              :opcoes="opcoesPerfil"
              :disabled="salvando || carregando"
              @update:model-value="formulario.unidade = ''"
            />

            <BaseDropdown
              v-model="formulario.unidade"
              rotulo="Unidade"
              :placeholder="formulario.tipo ? 'Selecione a unidade' : 'Selecione o perfil primeiro'"
              :opcoes="opcoesUnidade"
              :disabled="salvando || carregando || !opcoesUnidade.length"
            />

            <label>
              <span class="field-label">Senha inicial</span>
              <input
                v-model="formulario.senha"
                type="password"
                autocomplete="new-password"
                minlength="8"
                class="field"
                required
              />
            </label>

            <label>
              <span class="field-label">Confirmar senha</span>
              <input
                v-model="formulario.confirmacao"
                type="password"
                autocomplete="new-password"
                minlength="8"
                class="field"
                required
              />
            </label>

            <div class="flex flex-wrap gap-2 sm:col-span-2">
              <button
                type="submit"
                class="button-primary"
                :disabled="cadastroIncerto || !unidadesPermitidas.length"
              >
                {{ salvando ? 'Cadastrando…' : 'Cadastrar conta' }}
              </button>
              <button type="button" class="button-secondary" @click="fecharCadastro">
                Cancelar
              </button>
            </div>
          </fieldset>
        </form>
      </BasePanel>

      <BasePanel v-if="rede" titulo="Contas da equipe">
        <template #acoes>
          <label>
            <span class="field-label">Buscar por nome, usuário, perfil ou unidade</span>
            <input v-model="busca" type="search" class="field" />
          </label>
        </template>

        <div
          class="table-container"
          tabindex="0"
          role="region"
          aria-label="Tabela de contas da equipe"
        >
          <table class="data-table">
            <caption class="sr-only">Contas das unidades administradas</caption>
            <thead>
              <tr>
                <th scope="col">Nome e usuário</th>
                <th scope="col">Perfil</th>
                <th scope="col">Unidade</th>
                <th scope="col">Situação</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="conta in contasFiltradas" :key="conta.login">
                <th scope="row">
                  <span class="block font-semibold">{{ conta.nome }}</span>
                  <span class="text-xs text-muted">{{ conta.login }}</span>
                </th>
                <td>{{ conta.tipo_nome }}</td>
                <td>{{ conta.unidade_nome }}</td>
                <td>
                  <div class="flex flex-wrap justify-between items-center gap-2">
                    <BaseBadge :tom="conta.ativo ? 'verde' : 'cinza'">
                      {{ conta.ativo ? 'Ativa' : 'Desativada' }}
                    </BaseBadge>
                    <button
                      v-if="podeAlterarSituacao(conta)"
                      type="button"
                      class="button-secondary"
                      :disabled="carregando || salvando || !!loginEmAlteracao"
                      :aria-label="`${conta.ativo ? 'Desativar' : 'Reativar'} a conta de ${conta.nome}`"
                      @click="solicitarAlteracao(conta)"
                    >
                      {{
                        loginEmAlteracao === conta.login
                          ? 'Salvando…'
                          : conta.ativo ? 'Desativar' : 'Reativar'
                      }}
                    </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!contasFiltradas.length">
                <td colspan="4" class="empty-state">
                  {{ contas.length ? 'Nenhuma conta corresponde à busca.' : 'Nenhuma conta para exibir.' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </BasePanel>
    </template>
  </div>
</template>
