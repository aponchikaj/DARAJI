import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type Plugin } from 'vite'

/** Production builds only (dev needs inline scripts for HMR): CSP + referrer policy as meta tags. */
function securityHeaders(apiBase: string, supabaseUrl: string): Plugin {
  let apiOrigin = ''
  let authOrigin = ''
  try {
    authOrigin = new URL(supabaseUrl).origin // Supabase Auth (browser, auth only)
  } catch {
    // not configured
  }
  try {
    apiOrigin = new URL(apiBase).origin // absolute VITE_API_BASE_URL -> allow that origin too
  } catch {
    // relative (/api): same origin
  }
  const csp = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com data:",
    "img-src 'self' data: blob:",
    `connect-src 'self'${apiOrigin ? ` ${apiOrigin}` : ''}${authOrigin ? ` ${authOrigin}` : ''}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ')
  return {
    name: 'daraji-security-headers',
    apply: 'build',
    transformIndexHtml: () => [
      { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: csp }, injectTo: 'head-prepend' },
      { tag: 'meta', attrs: { name: 'referrer', content: 'strict-origin-when-cross-origin' }, injectTo: 'head-prepend' },
    ],
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, 'VITE_')
  return {
    plugins: [react(), tailwindcss(), securityHeaders(env.VITE_API_BASE_URL ?? '/api', env.VITE_SUPABASE_URL ?? '')],
    resolve: {
      alias: { '@': path.resolve(import.meta.dirname, './src') },
    },
    server: {
      proxy: { '/api': 'http://localhost:8000' },
    },
    build: {
      rolldownOptions: {
        output: {
          // Libraries change rarely: separate chunks stay cached while app code changes.
          codeSplitting: {
            groups: [
              { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/ },
              { name: 'data', test: /node_modules[\\/](@tanstack|zod|zustand)[\\/]/ },
              {
                name: 'ui',
                test: /node_modules[\\/](radix-ui|@radix-ui|@floating-ui|lucide-react|sonner|cn|class-variance-authority)[\\/]/,
              },
            ],
          },
        },
      },
    },
  }
})
