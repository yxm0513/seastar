<template>
  <div class="md-container">
    <component :is="docComponent"></component>
  </div>
</template>

<script>
import ApiEn from "./API.en.md";
import ApiZh from "./API.zh.md";
import ApiTw from "./API.zh-TW.md";

export default {
  name: "API",
  components: { ApiEn, ApiZh, ApiTw },
  computed: {
    docComponent() {
      const locale = String(this.$i18n.locale || "");
      if (locale === "zh-TW") return "ApiTw";
      return locale.startsWith("zh") ? "ApiZh" : "ApiEn";
    },
  },
};
</script>
