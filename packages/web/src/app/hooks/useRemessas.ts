import { ref, shallowRef } from 'vue'

import { useToast } from '../../composables/useToast'
import { ErroHttp } from '../../service/cliente'
import { remessasService } from '../../service/remessas'

export function useRemessas(aoExpirarSessao: () => Promise<unknown>) {
  const { notificarSucesso, notificarErro } = useToast()
  const catalogo = shallowRef<
    Awaited<ReturnType<typeof remessasService.consultarCatalogo>> | null
  >(null)
  const dados = shallowRef<
    Awaited<ReturnType<typeof remessasService.consultar>> | null
  >(null)

  const carregando = ref(false)
  const salvando = ref(false)
  const erroConsulta = ref('')
  const erroOperacao = ref('')

  async function carregar() {
    if (carregando.value) return false

    carregando.value = true
    erroConsulta.value = ''

    try {
      const [listas, info] = await Promise.all([
        remessasService.consultar(),
        remessasService.consultarCatalogo(),
      ])
      dados.value = listas
      catalogo.value = info
      return true
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
      } else {
        erroConsulta.value = falha instanceof Error
          ? falha.message
          : 'Não foi possível consultar pedidos e remessas.'
      }
      return false
    } finally {
      carregando.value = false
    }
  }

  async function executar<T>(
    gravar: () => Promise<T>,
    confirmar: (resposta: T) => string,
  ) {
    if (salvando.value || carregando.value || erroConsulta.value) return false

    salvando.value = true
    erroOperacao.value = ''

    try {
      let resposta: T

      try {
        resposta = await gravar()
      } catch (falha) {
        if (falha instanceof ErroHttp && falha.status === 401) {
          await aoExpirarSessao()
          return false
        }

        const mensagem = falha instanceof Error
          ? falha.message
          : 'Não foi possível concluir a operação.'

        const recusado = falha instanceof ErroHttp
          && [403, 404, 409, 422].includes(falha.status)

        erroOperacao.value = recusado
          ? mensagem
          : `${mensagem} Confira se a operação foi registrada antes de repetir.`

        if (!recusado) {
          erroConsulta.value = 'Atualize a lista para conferir o resultado da operação.'
        }

        notificarErro(erroOperacao.value)
        return false
      }

      const atualizado = await carregar()
      const mensagem = confirmar(resposta)

      notificarSucesso(
        atualizado ? mensagem : `${mensagem} A lista ainda não foi atualizada.`,
      )
      return true
    } finally {
      salvando.value = false
    }
  }

  return {
    catalogo,
    dados,
    carregando,
    salvando,
    erroConsulta,
    erroOperacao,
    carregar,
    executar,
  }
}