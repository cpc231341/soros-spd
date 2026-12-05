<script setup lang="ts" generic="T extends string">
import { computed, nextTick, ref, useId, watch } from 'vue'

const props = defineProps<{
  rotulo: string
  opcoes: readonly { valor: T; rotulo: string }[]
  placeholder: string
  disabled?: boolean
}>()

const valor = defineModel<T | ''>({ required: true })
const aberto = ref(false)
const gatilho = ref<HTMLButtonElement | null>(null)
const painel = ref<HTMLUListElement | null>(null)
const idPainel = useId()

const selecionada = computed(() =>
  props.opcoes.find((opcao) => opcao.valor === valor.value),
)

function fechar(devolverFoco = false) {
  aberto.value = false
  if (devolverFoco) gatilho.value?.focus()
}

function aoSair(evento: FocusEvent) {
  const componente = evento.currentTarget
  const destino = evento.relatedTarget

  if (
    componente instanceof HTMLElement &&
    destino instanceof Node &&
    componente.contains(destino)
  ) {
    return
  }

  fechar()
}

function selecionar(opcao: T) {
  valor.value = opcao
  fechar(true)
}

async function navegar(evento: KeyboardEvent) {
  if (evento.key === 'Escape' && aberto.value) {
    evento.preventDefault()
    evento.stopPropagation()
    fechar(true)
    return
  }

  if (
    props.disabled ||
    (evento.key !== 'ArrowDown' && evento.key !== 'ArrowUp')
  ) {
    return
  }

  evento.preventDefault()
  aberto.value = true
  await nextTick()

  const botoes = painel.value?.querySelectorAll<HTMLButtonElement>('button')
  if (!botoes?.length) return

  const atual = Array.from(botoes).findIndex(
    (botao) => botao === document.activeElement,
  )
  const passo = evento.key === 'ArrowDown' ? 1 : -1
  const proximo = atual === -1
    ? (passo === 1 ? 0 : botoes.length - 1)
    : (atual + passo + botoes.length) % botoes.length

  botoes[proximo]?.focus()
}

watch(() => props.disabled, (desabilitado) => {
  if (desabilitado) fechar()
})
</script>

<template>
  <div class="relative min-w-0" @focusout="aoSair" @keydown="navegar">
    <span class="field-label">{{ rotulo }}</span>

    <button
      ref="gatilho"
      type="button"
      class="field flex min-h-11 items-center justify-between gap-3 text-left
             disabled:cursor-not-allowed disabled:opacity-60"
      :disabled="disabled"
      :aria-label="`${rotulo}: ${selecionada?.rotulo ?? placeholder}`"
      :aria-expanded="aberto"
      :aria-controls="idPainel"
      @click="aberto = !aberto"
    >
      <span class="min-w-0" :class="{ 'text-muted': !selecionada }">
        {{ selecionada?.rotulo ?? placeholder }}
      </span>

      <svg
        aria-hidden="true"
        class="size-4 shrink-0 text-river"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path :d="aberto ? 'm6 15 6-6 6 6' : 'm6 9 6 6 6-6'" />
      </svg>
    </button>

    <Transition name="feedback">
      <ul
        v-show="aberto"
        :id="idPainel"
        ref="painel"
        :aria-label="`Opções de ${rotulo}`"
        class="absolute inset-x-0 top-full z-30 mt-2 max-h-48 overflow-y-auto
               rounded-lg border border-line bg-white p-2 shadow-md"
      >
        <li v-for="opcao in opcoes" :key="opcao.valor">
          <button
            type="button"
            class="flex min-h-10 w-full items-center justify-between gap-2
                   rounded-md px-3 py-2 text-left text-sm hover:bg-mist
                   focus-visible:-outline-offset-2"
            :class="opcao.valor === valor ? 'bg-mist font-semibold text-forest' : 'text-ink'"
            :aria-pressed="opcao.valor === valor"
            @click="selecionar(opcao.valor)"
          >
            <span>{{ opcao.rotulo }}</span>
            <span v-if="opcao.valor === valor" aria-hidden="true">✓</span>
          </button>
        </li>
      </ul>
    </Transition>
  </div>
</template>
