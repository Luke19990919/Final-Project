/** Colors/fonts come from CSS variables written by the generator from DesignSpec.chosen_style. */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        primary: 'var(--c-primary)', 'primary-fg': 'var(--c-primary-fg)',
        accent: 'var(--c-accent)', bg: 'var(--c-bg)', surface: 'var(--c-surface)',
        ink: 'var(--c-ink)', muted: 'var(--c-muted)', line: 'var(--c-line)',
        danger: 'var(--c-danger)', success: 'var(--c-success)',
      },
      borderRadius: { card: 'var(--radius)' },
      fontFamily: { sans: 'var(--font)' },
    },
  },
}
