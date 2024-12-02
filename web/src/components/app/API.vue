<template>
  <app>
    <div>
      <a href="/API.pdf" download="api.pdf">pdf</a> |
      <a href="/docs">api doc</a>
      <API></API>
    </div>
  </app>
</template>

<script>
import API from "./API.md";
import Main from "./Main.vue";
export default {
  components: {
    API,
    Main,
  },
};
</script>
