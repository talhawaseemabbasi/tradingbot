/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  // Dark-mode-first: index.html sets class="dark" on <html>, so the dark palette always applies.
  // The light variants remain in the components and apply if that class is removed.
  darkMode: 'class',
  theme: {
    extend: {},
  },
  plugins: [],
};
