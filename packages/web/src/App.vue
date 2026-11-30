<script setup lang="ts">
import { RouterView } from 'vue-router'
import AppToast from './app/components/AppToast.vue';
</script>

<template>
  <RouterView />
  <AppToast/>
</template>