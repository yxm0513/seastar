import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { marked } from 'marked'
import path from 'node:path'
import fs from 'node:fs'
import { gzipSync } from 'node:zlib'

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

function gzipAssets() {
  return {
    name: 'seastart-gzip-assets',
    apply: 'build',
    closeBundle() {
      const dist = path.resolve(root, 'dist')
      const walk = (dir) => {
        for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
          const full = path.join(dir, entry.name)
          if (entry.isDirectory()) walk(full)
          else if (/\.(js|css|html|svg|json|ico)$/.test(entry.name) && !entry.name.endsWith('.gz')) {
            const buf = fs.readFileSync(full)
            if (buf.length >= 1024) fs.writeFileSync(full + '.gz', gzipSync(buf, { level: 9 }))
          }
        }
      }
      if (fs.existsSync(dist)) walk(dist)
    },
  }
}

export default defineConfig({
  root,
  plugins: [vue(), markdownComponent(), gzipAssets(), Components({ dts: false, resolvers: [ElementPlusResolver({ importStyle: false })] })],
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
    chunkSizeWarningLimit: 1300,
  },
})
