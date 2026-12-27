import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { marked } from 'marked'
import path from 'node:path'

const root = path.dirname(new URL(import.meta.url).pathname)

function markdownComponent() {
  return {
    name: 'markdown-component',
    transform(code, id) {
      if (!id.split('?')[0].endsWith('.md')) return null
      const html = marked.parse(code)
      return {
        code: `import { h } from 'vue';
export default {
  name: 'MarkdownDoc',
  render() {
    return h('div', { class: 'markdown-body', innerHTML: ${JSON.stringify(html)} })
  }
}`,
        map: null,
      }
    },
  }
}

function runtimeConfig() {
  return {
    name: 'streamify-runtime-config',
    transformIndexHtml(html) {
      const config = {
        ip: process.env.APP_IP || '',
        port: Number(process.env.BE_PORT || 3700),
      }
      return html.replace(
        '<!--APP_CONFIG-->',
        `<script>window.__STREAMIFY_CONFIG__=${JSON.stringify(config)}</script>`
      )
    },
  }
}

export default defineConfig({
  root,
  plugins: [vue(), markdownComponent(), runtimeConfig()],
  resolve: {
    alias: {
      '@': path.resolve(root, 'src'),
      components: path.resolve(root, 'src/components'),
      utils: path.resolve(root, 'src/utils'),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 8000,
    fs: { allow: [root] },
    proxy: {
      '/__api': {
        target: process.env.SEASTART_BACKEND || 'http://127.0.0.1:3700',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/__api/, ''),
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
})
