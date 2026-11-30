import { ref, shallowRef } from 'vue'

import { useToast } from '../../composables/useToast'
import {
  atendimentosService,
  type AtendimentoApi,
  type NovoAtendimento,
} from '../../service/atendimentos'
import { ErroHttp } from '../../service/cliente'

type DadosFormulario = Omit<NovoAtendimento, 'id'>

function gerarId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export function useAtendimentos(unidade: string) {
  const { notificarSucesso, notificarErro } = useToast()

  const catalogo = shallowRef<
    Awaited<ReturnType<typeof atendimentosService.consultarCatalogo>> | null
  >(null)
  const historico = shallowRef<AtendimentoApi[]>([])
  const envioPendente = shallowRef<NovoAtendimento | null>(null)
  const resultado = shallowRef<AtendimentoApi | null>(null)
  const carregando = ref(false)
  const salvando = ref(false)
  const erroConsulta = ref('')
  const erroRegistro = ref('')

  async function carregar() {
    if (carregando.value) return

    carregando.value = true
    erroConsulta.value = ''

    try {
      const [dados, registros] = await Promise.all([
        atendimentosService.consultarCatalogo(),
        atendimentosService.listar(unidade),
      ])

      catalogo.value = dados
      historico.value = registros
    } catch (falha) {
      erroConsulta.value = falha instanceof Error
        ? falha.message
        : 'Não foi possível carregar os atendimentos.'
    } finally {
      carregando.value = false
    }
  }

  async function registrar(dados: DadosFormulario) {
    if (salvando.value || carregando.value) return false

    salvando.value = true
    erroRegistro.value = ''
    resultado.value = null

    const envio = envioPendente.value ?? { ...dados, id: gerarId() }
    envioPendente.value = envio

    try {
      const resposta = await atendimentosService.registrar(envio)

      envioPendente.value = null
      resultado.value = resposta

      historico.value = [
        resposta,
        ...historico.value.filter((item) => item.id !== resposta.id),
      ].slice(0, 200)

      await carregar()

      if (resposta.atendido) {
        notificarSucesso(
          erroConsulta.value
            ? 'Atendimento registrado. O histórico completo não pôde ser atualizado.'
            : 'Atendimento registrado.',
        )
      }

      return true
    } catch (falha) {
      const rejeitado = falha instanceof ErroHttp
        && (falha.status === 409 || falha.status === 422)

      const detalhe = falha instanceof Error
        ? falha.message
        : 'Não foi possível confirmar o registro.'

      if (rejeitado) {
        envioPendente.value = null
        erroRegistro.value = detalhe
      } else {
        erroRegistro.value =
          `${detalhe} Tente novamente para reenviar o mesmo registro.`
      }

      notificarErro(erroRegistro.value)
      return false
    } finally {
      salvando.value = false
    }
  }

  return {
    catalogo,
    historico,
    envioPendente,
    resultado,
    carregando,
    salvando,
    erroConsulta,
    erroRegistro,
    carregar,
    registrar,
  }
}