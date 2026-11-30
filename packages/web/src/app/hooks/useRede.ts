import { ref, shallowRef } from 'vue'

import { useToast } from '../../composables/useToast'
import { ErroHttp } from '../../service/cliente'
import { redeService } from '../../service/rede'

type DadosRede = Awaited<ReturnType<typeof redeService.consultar>>

export function useRede(aoExpirarSessao: () => Promise<unknown>) {
  const { notificarSucesso, notificarErro } = useToast()

  const dados = shallowRef<DadosRede | null>(null)
  const rodada = shallowRef<Record<string, boolean> | null>(null)
  const consultadoEm = ref<Date | null>(null)
  const carregando = ref(false)
  const sincronizando = ref(false)
  const erroConsulta = ref('')
  const erroRodada = ref('')

  async function consultar() {
    carregando.value = true
    erroConsulta.value = ''

    try {
      dados.value = await redeService.consultar()
      consultadoEm.value = new Date()
      return true
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return false
      }

      erroConsulta.value = falha instanceof Error
        ? falha.message
        : 'Não foi possível consultar o estado da rede.'
      return false
    } finally {
      carregando.value = false
    }
  }

  async function atualizar() {
    if (carregando.value || sincronizando.value) return
    await consultar()
  }

  async function sincronizar() {
    if (carregando.value || sincronizando.value) return

    sincronizando.value = true
    erroRodada.value = ''
    rodada.value = null

    try {
      const { resultado } = await redeService.sincronizar()
      rodada.value = resultado

      const respostas = Object.values(resultado)
      const sucessos = respostas.filter((ok) => ok).length
      const atualizado = await consultar()
      const aviso = atualizado ? '' : ' Os dados da rede ainda não foram atualizados.'

      if (!respostas.length) {
        notificarSucesso(`Este nó não tem vizinhos configurados.${aviso}`)
      } else if (sucessos === respostas.length) {
        notificarSucesso(`Troca concluída com todos os vizinhos.${aviso}`)
      } else {
        notificarErro(`Troca concluída com ${sucessos} de ${respostas.length} vizinhos.${aviso}`)
      }
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return
      }

      erroRodada.value =
        'Não foi possível confirmar o resultado da rodada. Atualize os dados para verificar o estado atual.'
      notificarErro(erroRodada.value)
    } finally {
      sincronizando.value = false
    }
  }

  return {
    dados,
    rodada,
    consultadoEm,
    carregando,
    sincronizando,
    erroConsulta,
    erroRodada,
    atualizar,
    sincronizar,
  }
}