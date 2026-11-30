import { readonly, shallowRef } from 'vue'

type Toast = {
  tipo: 'sucesso' | 'erro'
  mensagem: string
}

const toast = shallowRef<Toast | null>(null)
let temporizador: ReturnType<typeof setTimeout> | undefined

function fechar() {
  clearTimeout(temporizador)
  temporizador = undefined
  toast.value = null
}

function mostrar(tipo: Toast['tipo'], mensagem: string) {
  fechar()
  toast.value = { tipo, mensagem }

  if (tipo === 'sucesso') {
    temporizador = setTimeout(fechar, 5_000)
  }
}

export function useToast() {
  return {
    toast: readonly(toast),
    fechar,
    notificarSucesso: (mensagem: string) => mostrar('sucesso', mensagem),
    notificarErro: (mensagem: string) => mostrar('erro', mensagem),
  }
}