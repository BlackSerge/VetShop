import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { flushSync } from 'react-dom';

type Theme = 'light' | 'dark';

interface ThemeState {
  theme: Theme;
  toggleTheme: () => void;
}

const applyThemeClass = (theme: Theme) => {
  document.documentElement.classList.toggle('dark', theme === 'dark');
};

const prefersReducedMotion = () =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export const useThemeStore = create<ThemeState>()(
  persist(
    (set, get) => ({
      theme: 'light',
      toggleTheme: () => {
        const next: Theme = get().theme === 'light' ? 'dark' : 'light';
        const commit = () => {
          // flushSync: la vista nueva debe estar pintada cuando la transición toma su captura.
          flushSync(() => set({ theme: next }));
          applyThemeClass(next);
        };

        if (typeof document.startViewTransition !== 'function' || prefersReducedMotion()) {
          commit();
          return;
        }

        const root = document.documentElement;
        root.classList.add('theme-switching');
        const transition = document.startViewTransition(commit);
        transition.finished.finally(() => root.classList.remove('theme-switching'));
      },
    }),
    {
      name: 'theme-storage',
      onRehydrateStorage: () => (state) => applyThemeClass(state?.theme ?? 'light'),
    }
  )
);
