import { createI18n } from 'vue-i18n';
import zh from './zh.json';
import en from './en.json';
import enLocale from 'element-plus/es/locale/lang/en';
import zhLocale from 'element-plus/es/locale/lang/zh-cn';

const messages = {
  zh: { ...zh, ...zhLocale },
  en: { ...en, ...enLocale },
};

const i18n = createI18n({
  legacy: true,
  locale: localStorage.getItem('lang') || 'en',
  messages,
  silentTranslationWarn: true,
  fallbackLocale: 'en',
});

// Keep the Vue 2 `i18n.t(...)` helper working with Vue I18n 11
i18n.t = (...args) => i18n.global.t(...args);

export default i18n;
