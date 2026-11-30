import { requisitar } from './cliente'
import type {
  CatalogoSorosApi,
  EntradaEstoque,
  EstoqueApi,
  PerdaEstoque,
} from '../domains/estoque/types'

export const estoqueService = {
  consultar() {
    return requisitar<EstoqueApi>('/estoque')
  },

  consultarCatalogo() {
    return requisitar<CatalogoSorosApi>('/info')
  },

  registrarEntrada(entrada: EntradaEstoque) {
    return requisitar<unknown>('/entradas', {
      method: 'POST',
      body: JSON.stringify(entrada),
    })
  },

  registrarPerda(perda: PerdaEstoque) {
    return requisitar<unknown>('/perdas', {
      method: 'POST',
      body: JSON.stringify(perda),
    })
  },
}