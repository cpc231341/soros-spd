import { computed, ref, shallowRef } from 'vue'
import type {
  EntradaEstoque,
  EstoqueApi,
  PerdaEstoque,
} from '../../domains/estoque/types'
import { ErroHttp } from '../../service/cliente'
import { estoqueService } from '../../service/estoque'
import { useToast } from '../../composables/useToast'

export function useEstoque(aoExpirarSessao: () => Promise<void>) {
  const estoque = shallowRef<EstoqueApi | null>(null)
  const soros = shallowRef<Record<string, string>>({})
  const carregando = ref(true)
  const salvando = ref(false)
  const erroConsulta = ref('')
  const erroMovimentacao = ref('')
  const erroConsultaNotificado = ref(false)
  const erroMovimentacaoNotificado = ref(false)

  const { notificarSucesso, notificarErro } = useToast()

  const totalDisponivel = computed(() =>
    Object.values(estoque.value?.disponivel ?? {}).reduce(
      (total, qtd) => total + qtd,
      0,
    ),
  )

  const totalEmTransito = computed(() =>
    (estoque.value?.a_caminho ?? []).reduce(
      (total, remessa) => total + remessa.qtd,
      0,
    ),
  )

  function mensagem(falha: unknown, alternativa: string) {
    return falha instanceof Error ? falha.message : alternativa
  }

  async function carregar(manual = false) {
    carregando.value = true
    erroConsulta.value = ''
    erroConsultaNotificado.value = false

    try {
      const [saldo, catalogo] = await Promise.all([
        estoqueService.consultar(),
        estoqueService.consultarCatalogo(),
      ])

      estoque.value = saldo
      soros.value = catalogo.soros

      if (manual) {
        notificarSucesso('Saldo do estoque atualizado.')
      }
      return true
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return false
      }

      erroConsulta.value = mensagem(falha, 'Não foi possível consultar o estoque.')
      if (manual) {
        erroConsultaNotificado.value = true
        notificarErro(erroConsulta.value)
      }
      return false
    } finally {
      carregando.value = false
    }
  }

  async function movimentar(
    registrar: () => Promise<unknown>,
    confirmacao: string,
  ) {
    if (salvando.value || carregando.value || erroConsulta.value) return false

    salvando.value = true
    erroMovimentacao.value = ''
    erroMovimentacaoNotificado.value = false

    try {
      await registrar()
      const saldoAtualizado = await carregar()

      if (!saldoAtualizado) {
        notificarSucesso(`${confirmacao} O saldo exibido ainda não foi atualizado.`)
      } else {
        notificarSucesso(confirmacao)
      }

      return true
    } catch (falha) {
      if (falha instanceof ErroHttp && falha.status === 401) {
        await aoExpirarSessao()
        return false
      }

      erroMovimentacao.value = mensagem(falha, 'Não foi possível registrar.')
      if (!(falha instanceof ErroHttp) || falha.status >= 500) {
        erroMovimentacao.value +=
          ' A gravação não pôde ser confirmada. Atualize o estoque e confira o lote antes de reenviar.'
      }
      erroMovimentacaoNotificado.value = true
      notificarErro(erroMovimentacao.value)
      return false
    } finally {
      salvando.value = false
    }
  }

  return {
    estoque,
    soros,
    carregando,
    salvando,
    erroConsulta,
    erroMovimentacao,
    erroConsultaNotificado,
    erroMovimentacaoNotificado,
    totalDisponivel,
    totalEmTransito,
    carregar,
    registrarEntrada: (dados: EntradaEstoque) =>
      movimentar(() => estoqueService.registrarEntrada(dados), 'Entrada registrada.'),
    registrarPerda: (dados: PerdaEstoque) =>
      movimentar(
        () => estoqueService.registrarPerda(dados),
        dados.motivo === 'descarte' ? 'Descarte registrado.' : 'Perda registrada.',
      ),
  }
}
