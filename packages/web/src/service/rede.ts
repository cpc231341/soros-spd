import { requisitar } from './cliente'

export interface VizinhoApi {
  id: string
  nome: string
  ultimo_ok_ha_s: number | null
  erro: string | null
}

interface SincronizacaoApi {
  vetor: Record<string, number>
  eventos: number
  resumo: string
  intervalo_s: number
  metricas: {
    trocas_ok: number
    trocas_falhas: number
    eventos_recebidos: number
    eventos_enviados: number
  }
  vizinhos: VizinhoApi[]
}

interface InfoRedeApi {
  id: string
  nome: string
  unidades: Record<string, { nome: string }>
}

interface ResultadoRodadaApi {
  resultado: Record<string, boolean>
}

export const redeService = {
  async consultar() {
    const [info, sincronizacao] = await Promise.all([
      requisitar<InfoRedeApi>('/info'),
      requisitar<SincronizacaoApi>('/sincronizacao'),
    ])

    return { info, sincronizacao }
  },

  sincronizar() {
    return requisitar<ResultadoRodadaApi>(
      '/sincronizar',
      { method: 'POST' },
      90_000,
    )
  },
}