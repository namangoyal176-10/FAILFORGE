import tailwind from "@tailwindcss/vite";
export default {
  plugins: [tailwind()],
  server: {
    fs: {
      deny: [
        "**/.failforge/**",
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
