import { requisitar } from './cliente'

export interface PedidoApi {
  id: string
  unidade: string
  para: string
  soro: string
  qtd: number
  data: string
}

export interface RemessaApi {
  id: string
  origem: string
  destino: string
  soro: string
  qtd: number
  data: string
}

interface RemessasApi {
  chegando: RemessaApi[]
  enviadas: RemessaApi[]
  pedidos_recebidos: PedidoApi[]
  meus_pedidos: PedidoApi[]
}

interface CatalogoApi {
  id: string
  pai: string | null
  abastece: string[]
  soros: Record<string, string>
  unidades: Record<string, { nome: string }>
}

interface RecebimentoApi {
  qtd: number
  divergencia: number
}

export interface DadosEnvio {
  destino: string
  soro: string
  qtd: number
  pedido?: string
}

function postar<T>(caminho: string, dados: object) {
  return requisitar<T>(caminho, {
    method: 'POST',
    body: JSON.stringify(dados),
  })
}

export const remessasService = {
  consultar: () => requisitar<RemessasApi>('/remessas'),
  consultarCatalogo: () => requisitar<CatalogoApi>('/info'),
  pedir: (soro: string, qtd: number) =>
    postar<PedidoApi>('/pedidos', { soro, qtd }),
  enviar: (dados: DadosEnvio) =>
    postar<RemessaApi>('/remessas', dados),
  receber: (id: string, qtd: number) =>
    postar<RecebimentoApi>(`/remessas/${encodeURIComponent(id)}/receber`, { qtd }),
}