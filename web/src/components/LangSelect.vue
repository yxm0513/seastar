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
  margin-top: 3px;
  width: 50px;
  height: 0.8rem;
}
.language-selector select {
  border: none;
  outline: none;
  background-color: transparent;
}

.language-selector select:focus {
  border: none;
  outline: none;
  background-color: transparent;
}
</style>