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
import app from "./app.vue";
export default {
  components: {
    API,
    app,
  },
};
</script>
