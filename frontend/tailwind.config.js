/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Surface/text tokens are driven by CSS variables (see index.css) so
        // the whole UI flips between light and dark via the `.dark` class.
        // The `rgb(var(--x) / <alpha-value>)` form keeps Tailwind opacity
        // modifiers (e.g. bg-surface/80) working.
        canvas: "rgb(var(--c-canvas) / <alpha-value>)",
        surface: "rgb(var(--c-surface) / <alpha-value>)",
        surface2: "rgb(var(--c-surface2) / <alpha-value>)",
        edge: "rgb(var(--c-edge) / <alpha-value>)",
        ink: "rgb(var(--c-ink) / <alpha-value>)",
        muted: "rgb(var(--c-muted) / <alpha-value>)",
        // Accents stay constant across themes.
        accent: "#4F46E5", // royal indigo
        accent2: "#7C3AED", // violet
        gold: "#B8902E", // restrained royal gold
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        serif: ['"Playfair Display"', "Georgia", "serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(79,70,229,0.14), 0 14px 34px -16px rgba(79,70,229,0.40)",
        soft: "0 10px 30px -14px rgba(30,41,59,0.18)",
        card: "0 1px 2px rgba(16,24,40,0.04), 0 8px 24px -16px rgba(16,24,40,0.18)",
      },
      backgroundImage: {
        "accent-grad": "linear-gradient(135deg,#4F46E5 0%,#7C3AED 100%)",
        "gold-grad": "linear-gradient(135deg,#C8A24A 0%,#B8902E 100%)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        pulseDot: {
          "0%,100%": { opacity: "0.35" },
          "50%": { opacity: "1" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.35s ease-out",
        pulseDot: "pulseDot 1.2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
