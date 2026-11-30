<script setup lang="ts">
import { useToast } from '../../composables/useToast';


const { toast, fechar } = useToast()
</script>

<template>
  <Teleport to="body">
    <div role="status" aria-atomic="true" class="sr-only">
      {{ toast?.tipo === 'sucesso' ? toast.mensagem : '' }}
    </div>

    <div role="alert" aria-atomic="true" class="sr-only">
      {{ toast?.tipo === 'erro' ? toast.mensagem : '' }}
    </div>

    <div class="pointer-events-none fixed inset-x-4 top-4 z-50 sm:left-auto sm:w-96">
      <Transition name="toast">
        <div
          v-if="toast"
          class="pointer-events-auto flex items-start gap-3 rounded-lg
                 border border-l-4 bg-white p-4 shadow-md"
          :class="toast.tipo === 'sucesso'
            ? 'border-line border-l-river'
            : 'border-red-200 border-l-red-700'"
        >
          <div class="min-w-0 flex-1">
            <p
              class="text-sm font-semibold"
              :class="toast.tipo === 'sucesso' ? 'text-forest' : 'text-red-800'"
            >
              {{ toast.tipo === 'sucesso' ? 'Sucesso' : 'Erro' }}
            </p>

            <p class="mt-1 wrap-break-word text-sm leading-5 text-ink">
              {{ toast.mensagem }}
            </p>
          </div>

          <button
            type="button"
            class="grid size-9 shrink-0 place-items-center rounded-md
                   text-lg text-muted hover:bg-mist hover:text-forest"
            aria-label="Fechar notificação"
            @click="fechar"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>