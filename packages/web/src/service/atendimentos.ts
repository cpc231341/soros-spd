import { requisitar } from "./cliente"

export type Gravidade = 'leve' | 'moderado' | 'grave'

export interface NovoAtendimento {
  id: string
  agravo: string
  gravidade: Gravidade
  ampolas: number
  data: string
}

export interface AtendimentoApi {
  id: string
  data: string
  agravo: string
  gravidade: string
  ampolas: number
  soro: string | null
  atendido: boolean
  encaminhado_para: string | null
}

interface CatalogoAtendimentos {
  hoje: string
  agravos: Record<string, { nome: string }>
  soros: Record<string, string>
  unidades: Record<string, { nome: string }>
}

export const atendimentosService = {
  consultarCatalogo(){
    return requisitar<CatalogoAtendimentos>('/info')
  },

  listar(unidade: string) {
    const parametros = new URLSearchParams({ unidade })
    return requisitar<AtendimentoApi[]>(`/casos?${parametros}`)
  },

  registrar(atendimento: NovoAtendimento) {
    return requisitar<AtendimentoApi>('/casos', {
      method: 'POST',
      body: JSON.stringify(atendimento),
    })
  },
}