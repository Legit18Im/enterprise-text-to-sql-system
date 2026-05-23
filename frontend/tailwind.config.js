/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        brand: {
          50:  "#eef2ff",
          100: "#e0e7ff",
          200: "#c7d2fe",
          300: "#a5b4fc",
          400: "#818cf8",
          500: "#6366f1",
          600: "#4f46e5",
          700: "#4338ca",
          800: "#3730a3",
          900: "#1e1b4b",
          950: "#0f0e2e",
        },
        surface: {
          50:  "#f8fafc",
          100: "#f1f5f9",
          800: "#1e2433",
          850: "#171d2e",
          900: "#111827",
          950: "#0a0e1a",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "ui-monospace", "monospace"],
      },
      backgroundImage: {
        "hero-gradient": "linear-gradient(135deg, #0f0e2e 0%, #1e1b4b 40%, #1e2433 100%)",
        "card-gradient": "linear-gradient(145deg, rgba(255,255,255,0.04) 0%, rgba(255,255,255,0.01) 100%)",
      },
      boxShadow: {
        "glow-brand": "0 0 20px rgba(99, 102, 241, 0.25)",
        "glow-sm": "0 0 10px rgba(99, 102, 241, 0.15)",
        "dark-sm": "0 1px 3px rgba(0,0,0,0.4)",
        "dark-md": "0 4px 12px rgba(0,0,0,0.5)",
        "dark-lg": "0 8px 32px rgba(0,0,0,0.6)",
      },
      animation: {
        "fade-in": "fadeIn 0.3s ease-out",
        "slide-up": "slideUp 0.3s ease-out",
        "pulse-slow": "pulse 3s cubic-bezier(0.4,0,0.6,1) infinite",
      },
      keyframes: {
        fadeIn: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        slideUp: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
    },
  },
  plugins: [],
};
