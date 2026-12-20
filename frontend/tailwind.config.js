/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#0b1120",
        panel: "#111a2e",
        borderc: "#1e293b",
      },
    },
  },
  plugins: [],
};
