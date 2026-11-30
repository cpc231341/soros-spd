import { computed, ref, shallowRef } from 'vue'
import { ErroHttp } from '../../service/cliente'
import { painelPoloService } from '../../service/painel-polo'

type DadosPainelPolo = Awaited<ReturnType<typeof painelPoloService.consultar>>

export function usePainelPolo(aoExpirarSessao: () => Promise<unknown>) {
  const dados = shallowRef<DadosPainelPolo | null>(null)
  const consultadoEm = shallowRef<Date | null>(null)
  const carregando = ref(false)
  const erro = ref('')
  const unidadeSelecionada = ref('')
  const somenteComSugestao = ref(false)

  const sugestoesFiltradas = computed(() =>
    (dados.value?.sugestoes ?? []).filter((item) => {
      const correspondeUnidade =
        !unidadeSelecionada.value || item.unidade === unidadeSelecionada.value

      const temSugestao = item.atualizado_ha_s !== null && item.sugestao > 0

      return correspondeUnidade && (!somenteComSugestao.value || temSugestao)
    }),
  )

  async function carregar() {
    if (carregando.value) return

    carregando.value = true
    erro.value = ''

    try {
      dados.value = await painelPoloService.consultar()
      consultadoEm.value = new Date()
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return
      }

      if (falha instanceof ErroHttp && falha.status === 403) {
        dados.value = null
        consultadoEm.value = null
        erro.value = 'Sua conta não tem permissão para consultar este painel.'
        return
      }

      erro.value = 'Não foi possível atualizar o painel. Tente novamente.'
    } finally {
      carregando.value = false
    }
  }

  return {
    dados,
    consultadoEm,
    carregando,
    erro,
    unidadeSelecionada,
    somenteComSugestao,
    sugestoesFiltradas,
    carregar,
  }
}