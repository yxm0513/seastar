<template>
  <div class="md-container">
    <component :is="docComponent"></component>
  </div>
</template>

<script>
import AboutEn from "./About.en.md";
import AboutZh from "./About.zh.md";

export default {
  name: "About",
  components: { AboutEn, AboutZh },
  computed: {
    docComponent() {
      return this.$i18n.locale === "zh" ? "AboutZh" : "AboutEn";
    },
  },
};
</script>
