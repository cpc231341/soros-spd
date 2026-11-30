export interface LoteEstoqueApi {
  lote: string;
  soro: string;
  validade: string;
  qtd: number;
  vencido: boolean
  vence_em_duas: number;
}

export interface EstoqueApi {
  unidade: string
  lotes: LoteEstoqueApi[]
  total: number
  capacidade: number
  livre: number
  a_caminho: { qtd: number }[]
  disponivel: Record<string, number>
}

export interface CatalogoSorosApi {
  soros: Record<string, string>
}

export interface EntradaEstoque {
  soro:string
  lote:string
  validade:string
  qtd:number
}

export interface PerdaEstoque {
  lote:string
  qtd:number
  motivo: 'perda' | 'descarte'
}