import { createI18n } from 'vue-i18n';
import zh from './zh.json';
import zhTW from './zh-TW.json';
import en from './en.json';
import enLocale from 'element-plus/es/locale/lang/en';
import zhLocale from 'element-plus/es/locale/lang/zh-cn';
import zhTWLocale from 'element-plus/es/locale/lang/zh-tw';

const messages = {
  zh: { ...zh, ...zhLocale },
  'zh-TW': { ...zhTW, ...zhTWLocale },
  en: { ...en, ...enLocale },
};

const SUPPORTED = ['zh', 'zh-TW', 'en'];
const stored = localStorage.getItem('lang');

const i18n = createI18n({
  legacy: true,
  locale: SUPPORTED.includes(stored) ? stored : 'zh',
  messages,
  silentTranslationWarn: true,
  fallbackLocale: 'en',
});

// Compatibility helper for i18n.t(...) with Vue I18n 11
i18n.t = (...args) => i18n.global.t(...args);

export default i18n;
