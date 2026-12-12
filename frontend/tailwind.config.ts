import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // KSEB-utility inspired palette: deep navy + amber accent.
        brand: {
          50: "#eef4ff", 100: "#dbe6fe", 200: "#bfd3fe", 300: "#93b4fd",
          400: "#608ffa", 500: "#3b6bf6", 600: "#254deb", 700: "#1d3ad8",
          800: "#1e32af", 900: "#1e2f8a", 950: "#172054",
        },
        power: {
          400: "#fbbf24", 500: "#f59e0b", 600: "#d97706",
        },
      },
      fontFamily: {
        sans: [
          "system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue",
          "Noto Sans", "Arial", "sans-serif",
        ],
        malayalam: [
          "Noto Sans Malayalam", "Manjari", "Rachana", "AnjaliOldLipi",
          "system-ui", "sans-serif",
        ],
      },
      boxShadow: {
        card: "0 1px 2px 0 rgb(16 24 40 / 0.06), 0 1px 3px 0 rgb(16 24 40 / 0.10)",
      },
    },
  },
  plugins: [],
} satisfies Config;
