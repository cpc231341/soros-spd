import { ref, shallowRef } from 'vue'

import { useToast } from '../../composables/useToast'
import type { UsuarioAutenticado } from '../../domains/auth/types'
import { ErroHttp } from '../../service/cliente'
import { equipeService, type NovaConta } from '../../service/equipe'

export function useEquipe(aoExpirarSessao: () => Promise<unknown>) {
  const { notificarSucesso, notificarErro } = useToast()

  const contas = shallowRef<UsuarioAutenticado[]>([])
  const rede = shallowRef<
    Awaited<ReturnType<typeof equipeService.consultarRede>> | null
  >(null)

  const carregando = ref(false)
  const salvando = ref(false)
  const loginEmAlteracao = ref<string | null>(null)
  const erroConsulta = ref('')
  const erroCadastro = ref('')
  const cadastroIncerto = ref(false)

  async function carregar() {
    if (carregando.value || salvando.value || loginEmAlteracao.value) return

    carregando.value = true
    erroConsulta.value = ''

    try {
      const [lista, dadosRede] = await Promise.all([
        equipeService.listar(),
        equipeService.consultarRede(),
      ])

      contas.value = lista
      rede.value = dadosRede
      cadastroIncerto.value = false
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
      } else {
        erroConsulta.value = falha instanceof Error
          ? falha.message
          : 'Não foi possível consultar as contas.'
      }
    } finally {
      carregando.value = false
    }
  }

  async function cadastrar(dados: NovaConta) {
    if (salvando.value || carregando.value || loginEmAlteracao.value || cadastroIncerto.value) return false

    salvando.value = true
    erroCadastro.value = ''

    try {
      const conta = await equipeService.cadastrar(dados)
      contas.value = [
        conta,
        ...contas.value.filter((item) => item.login !== conta.login),
      ]

      notificarSucesso(`Conta de ${conta.nome} cadastrada.`)
      return true
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return false
      }

      const recusado = falha instanceof ErroHttp
        && [403, 409, 422].includes(falha.status)

      const mensagem = falha instanceof Error
        ? falha.message
        : 'Não foi possível confirmar o cadastro.'

      cadastroIncerto.value = !recusado
      erroCadastro.value = recusado
        ? mensagem
        : `${mensagem} Atualize a lista e confira o usuário antes de tentar novamente.`

      notificarErro(erroCadastro.value)
      return false
    } finally {
      salvando.value = false
    }
  }

  async function alterarSituacao(login: string, ativo: boolean) {
    if (carregando.value || salvando.value || loginEmAlteracao.value) return

    loginEmAlteracao.value = login
    try {
      const atualizada = await equipeService.alterarSituacao(login, ativo)
      contas.value = contas.value.map((conta) => conta.login === login ? atualizada : conta)
      notificarSucesso(atualizada.ativo
        ? `Conta de ${atualizada.nome} ativa.`
        : `Conta de ${atualizada.nome} desativada.`)
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
      } else {
        const mensagem = falha instanceof Error
          ? falha.message
          : 'Não foi possível confirmar a alteração.'
        notificarErro(`${mensagem} Atualize a lista para conferir a situação da conta.`)
      }
    } finally {
      loginEmAlteracao.value = null
    }
  }

  return {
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
  }
}
