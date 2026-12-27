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
import i18n from '../lang/index'

export default {
  name: 'LanguageSelector',
  data() {
    return {
      selectedLanguage: this.$i18n.locale || "en",
      languages: {
        en: 'EN',
        zh: i18n.t('中文'),
      }
    };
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
  width: 62px;
}
.language-selector select {
  width: 100%;
  height: 32px;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background-color: #f8fafc;
  color: var(--sf-text-secondary);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 0 6px;
  outline: none;
  cursor: pointer;
}
.language-selector select:hover,
.language-selector select:focus {
  border-color: var(--sf-brand);
  color: var(--sf-brand);
}
</style>