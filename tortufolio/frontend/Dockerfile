# Imagen para DESARROLLO (el servidor de Vite). La de producción con Nginx se hará al montar la demo.
FROM node:22-alpine

WORKDIR /app

# Primero solo las dependencias: Docker reutiliza esta capa mientras no cambien.
COPY package.json package-lock.json ./
# "ci" instala exactamente las versiones anotadas en package-lock.json
RUN npm ci

COPY . .

# --host: escucha fuera del contenedor, si no el navegador no llega
CMD ["npm", "run", "dev", "--", "--host"]
