/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        cream: "#F8F4EC",
        paper: "#FFFDF9",
        latte: "#EFE8DC",
        linen: "#F3EDE2",
        parchment: "#E6DCCB",
        borderSoft: "#DDD2C0",
        borderStrong: "#C4B59E",
        espresso: "#1E1611",
        cocoa: "#43352B",
        taupe: "#69584B",
        mocha: "#7A4930",
        mochaDark: "#5C3522",
        sageBg: "#EAF0E7",
        sageText: "#2F4A2D",
        sageBorder: "#B4C6AF",
        ochreBg: "#F7ECD8",
        ochreText: "#6E4414",
        ochreBorder: "#D6B785",
        rustBg: "#F5E5E0",
        rustText: "#7C2F24",
        rustBorder: "#D5ACA2",
      },
      fontFamily: {
        serif: ['"Newsreader"', "Georgia", '"Times New Roman"', "serif"],
        sans: ['"IBM Plex Sans"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
