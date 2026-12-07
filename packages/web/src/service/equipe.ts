import type { TipoUsuario, UsuarioAutenticado } from '../domains/auth/types'
import { requisitar } from './cliente'

export interface NovaConta {
  login: string
  nome: string
  tipo: TipoUsuario
  unidade: string
  senha: string
}

interface RedeEquipeApi {
  id: string
  abastece: string[]
  unidades: Record<string, {
    nome: string
    nivel: string
  }>
}

export const equipeService = {
  listar() {
    return requisitar<UsuarioAutenticado[]>('/usuarios')
  },

  consultarRede() {
    return requisitar<RedeEquipeApi>('/info')
  },

  cadastrar(conta: NovaConta) {
    return requisitar<UsuarioAutenticado>('/usuarios', {
      method: 'POST',
      body: JSON.stringify(conta),
    })
  },

  alterarSituacao(login: string, ativo: boolean) {
    return requisitar<UsuarioAutenticado>(`/usuarios/${encodeURIComponent(login)}/situacao`, {
      method: 'POST',
      body: JSON.stringify({ ativo }),
    })
  },
}
