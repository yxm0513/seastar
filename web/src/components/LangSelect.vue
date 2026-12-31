<template>
  <div class="language-selector">
    <select v-model="selectedLanguage" @change="changeLanguage">
      <option v-for="(language, code) in languages" :key="code" :value="code">
        {{ language }}
      </option>
    </select>
  </div>
</template>

<script>
export default {
  name: 'LanguageSelector',
  data() {
    return {
      selectedLanguage: this.$i18n.locale || "zh",
    };
  },
  computed: {
    languages() {
      return {
        zh: this.$t('language.zh'),
        'zh-TW': this.$t('language.zhTW'),
        en: this.$t('language.en'),
      };
    },
  },
  watch: {
    "$i18n.locale"(value) {
      this.selectedLanguage = value || "zh";
    },
  },
  methods: {
    changeLanguage() {
      this.$i18n.locale = this.selectedLanguage;
      localStorage.setItem('lang', this.selectedLanguage);
    }
  }
};
</script>

<style scoped>
.language-selector {
  width: 72px;
}
.language-selector select {
  width: 100%;
  height: 32px;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background-color: #f3f4f6;
  color: var(--sf-ink);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  padding: 0 6px;
  outline: none;
  cursor: pointer;
}
.language-selector select:hover,
.language-selector select:focus {
  border-color: var(--sf-border-strong);
  color: var(--sf-ink);
}
</style>