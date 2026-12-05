<script setup lang="ts">
import { ref } from 'vue'
import { RouterView } from 'vue-router'

import AppHeader from '../components/AppHeader.vue'
import AppSidebar from '../components/AppSidebar.vue'

const sidebarExpandida = ref(true)
</script>

<template>
  <div
    class="min-h-screen bg-canvas text-ink"
    :style="{ '--sidebar-largura': sidebarExpandida ? '18rem' : '5rem' }"
  >
    <a href="#conteudo" class="skip-link">
      Pular para o conteúdo
    </a>

    <AppSidebar v-model:expandida="sidebarExpandida" />

    <div class="conteudo-com-sidebar lg:ml-[var(--sidebar-largura)]">
      <AppHeader />

      <main
        id="conteudo"
        tabindex="-1"
        class="mx-auto max-w-400 p-5 sm:p-8 lg:p-10"
      >
        <RouterView v-slot="{ Component, route }">
          <Transition name="page" mode="out-in">
            <div :key="route.path">
              <component :is="Component" />
            </div>
          </Transition>
        </RouterView>
      </main>

      <footer
        class="flex flex-wrap justify-between gap-2
               px-5 pb-6 text-xs text-muted sm:px-8 lg:px-10"
      >
        <p>AMpolo · Logística de soros antivenenos</p>
        <p>Informações conforme a última consulta ao nó</p>
      </footer>
    </div>
  </div>
</template>
