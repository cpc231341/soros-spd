import type { InformacoesPainelApi, PainelApi } from '../domains/painel/types'
import { requisitar } from './cliente'

interface SugestaoReposicaoApi {
  unidade: string
  nome: string
  soro: string
  tem: number
  a_caminho: number
  alvo: number
  sugestao: number
  motivo: string
  atualizado_ha_s: number | null
}

export const painelPoloService = {
  async consultar() {
    const [info, painel, sugestoes] = await Promise.all([
      requisitar<InformacoesPainelApi>('/info'),
      requisitar<PainelApi>('/painel'),
      requisitar<SugestaoReposicaoApi[]>('/sugestoes'),
    ])

    return { info, painel, sugestoes }
  },
}