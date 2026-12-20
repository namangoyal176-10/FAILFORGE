import tailwind from "@tailwindcss/vite";
export default {
  plugins: [tailwind()],
  server: {
    fs: {
      deny: [
        "**/*.db*",
        "**/.git/**",
        "**/.env*",
        "**/.venv/**",
        "**/*.log",
        "**/*.pem",
        "**/*.key",
      ],
    },
  },
};
