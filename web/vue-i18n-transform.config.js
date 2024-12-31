module.exports = {
  entry: 'src',
  outdir: 'src/lang-new',
  exclude: ['src/lang/th.json'],
  extensions: ['.vue', '.js'],
  single: false,
  filename: 'zh',
  useChineseKey: true
};

//npx vue-i18n-transform