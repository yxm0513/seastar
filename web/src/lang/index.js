import VueI18n from 'vue-i18n'
import Vue from 'vue'
import zh from './zh.json'
import en from './en.json'
import enLocale from 'element-ui/lib/locale/lang/en'
import zhLocale from 'element-ui/lib/locale/lang/zh-CN'

Vue.use(VueI18n)

const messages = {
		'zh': {...zh, ...zhLocale},
		'en': {...en, ...enLocale}
}

export default new VueI18n({
	locale: localStorage.getItem('lang') || 'en',
	messages,
	silentTranslationWarn: true,
  	fallbackLocale: 'en',
})
