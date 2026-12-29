/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Pretendard", "Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "Consolas", "monospace"],
      },
      colors: {
        lab: {
          bg: "#090d16",
          surface: "#0f1623",
          panel: "#141d2e",
          border: "#22304a",
          accent: "#38bdf8",
        },
      },
    },
  },
  plugins: [],
};
