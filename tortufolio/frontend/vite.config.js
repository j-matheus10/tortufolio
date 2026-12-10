// Configuración de Vite: el servidor de desarrollo y el empaquetador del front.
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'   // permite escribir JSX y recargar sin perder el estado

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    strictPort: true,                       // si el 3000 está ocupado, falla en vez de usar otro
    proxy: {
      // Todo lo que el navegador pida a /api/... lo reenvía Vite al backend.
      // Para el navegador es el mismo origen, por eso no hace falta CORS.
      '/api': {
        // En Docker el backend se llama "backend"; fuera de Docker está en localhost.
        target: process.env.API_URL || 'http://localhost:8000',
        // El backend no conoce el prefijo: /api/auth/login llega como /auth/login
        rewrite: (ruta) => ruta.replace(/^\/api/, ''),
      },
    },
    // En Windows, Docker no avisa cuando cambia un archivo: hay que revisarlos cada cierto tiempo.
    watch: process.env.VIGILAR_POR_SONDEO ? { usePolling: true, interval: 300 } : undefined,
  },
})
