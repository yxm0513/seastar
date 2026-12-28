<template>
  <div class="md-container">
    <component :is="docComponent"></component>
  </div>
</template>

<script>
import ApiEn from "./API.en.md";
import ApiZh from "./API.zh.md";

export default {
  name: "API",
  components: { ApiEn, ApiZh },
  computed: {
    docComponent() {
      return this.$i18n.locale === "zh" ? "ApiZh" : "ApiEn";
    },
  },
};
</script>
