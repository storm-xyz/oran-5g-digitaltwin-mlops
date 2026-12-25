export default {
  content: [
    "./index.html",
    "./src/**/*.{js,jsx,ts,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        'cream': {
          50:  '#FCFBF9',
          100: '#FAF8F5',
          200: '#F5F1EB',
          300: '#EBE5DC',
          400: '#DDD5C7',
          500: '#C7BCAB',
          600: '#A89B87',
          700: '#847864',
          800: '#5E5443',
          900: '#3D362B',
        },
        'espresso': {
          50:  '#F5F5F4',
          100: '#E7E5E4',
          200: '#D6D3D1',
          300: '#A8A29E',
          400: '#78716C',
          500: '#57534E',
          600: '#44403C',
          700: '#292524',
          800: '#1C1917',
          900: '#0C0A09',
        },
        'sage': {
          50:  '#F0FDF4',
          100: '#DCFCE7',
          200: '#BBF7D0',
          300: '#86EFAC',
          400: '#4ADE80',
          500: '#22C55E',
          600: '#16A34A',
          700: '#15803D',
          800: '#166534',
          900: '#14532D',
        },
        'caramel': {
          50:  '#FFFBEB',
          100: '#FEF3C7',
          200: '#FDE68A',
          300: '#FCD34D',
          400: '#FBBF24',
          500: '#F59E0B',
          600: '#D97706',
          700: '#B45309',
          800: '#92400E',
          900: '#78350F',
        },
        'terracotta': {
          500: '#C25E38',
          600: '#A84C2A',
        }
      },
      boxShadow: {
        'cream-sm': '0 1px 3px rgba(68, 64, 60, 0.04), 0 1px 2px rgba(68, 64, 60, 0.02)',
        'cream-md': '0 4px 16px -2px rgba(68, 64, 60, 0.06), 0 2px 4px -1px rgba(68, 64, 60, 0.03)',
        'cream-lg': '0 12px 32px -4px rgba(68, 64, 60, 0.08), 0 4px 12px -2px rgba(68, 64, 60, 0.04)',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0', transform: 'translateY(6px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideDown: {
          '0%': { opacity: '0', transform: 'translateY(-10px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'fade-in': 'fadeIn 0.35s ease-out both',
        'slide-down': 'slideDown 0.28s ease-out both',
      },
    },
  },
  plugins: [],
};
