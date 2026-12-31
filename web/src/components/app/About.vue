<template>
  <div class="md-container">
    <component :is="docComponent"></component>
  </div>
</template>

<script>
import AboutEn from "./About.en.md";
import AboutZh from "./About.zh.md";
import AboutTw from "./About.zh-TW.md";

export default {
  name: "About",
  components: { AboutEn, AboutZh, AboutTw },
  computed: {
    docComponent() {
      const locale = String(this.$i18n.locale || "");
      if (locale === "zh-TW") return "AboutTw";
      return locale.startsWith("zh") ? "AboutZh" : "AboutEn";
    },
  },
};
</script>
