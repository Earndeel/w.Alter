import type { Config } from "tailwindcss";

// W.Alter colours: pure black surfaces, #01B7FF contrast. The neutrals and state dots are those of the mockup the
// owner validated (2026-11-14); no other palette.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Portal palette (core/engine/walter_engine/ui/style.css, ChatGPT-like since 28/11, cards #212121 since 01/12):
        // the board lives inside the Portal (command center, 2026-12-14). Old names kept, values remapped.
        black: "#171717",          // --main-bg
        walter: "#2f7cf6",         // --blue
        line: "#2a2a2a",
        line2: "#303030",
        row: "#242424",
        muted: "#8f8f8f",
        faint: "#6e6e6e",
        soft: "#b4b4b4",
        text: "#e3e3e3",
        bright: "#ececec",
        hover: "#212121",
        sel: "#2a2a2a",
        band: "#1b1b1b",
        card: "#212121",           // --ws
        card2: "#2a2a2a",          // --l3
        card3: "#303030",          // --l4
        ok: "#3ddc97",
        wait: "#e6c46a",
        late: "#f25c5c",
      },
      fontFamily: { sans: ["-apple-system", "BlinkMacSystemFont", "Inter", "Segoe UI", "sans-serif"] },
    },
  },
  plugins: [],
} satisfies Config;
