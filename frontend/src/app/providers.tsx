import { QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { ApiModeProvider } from '@/app/ApiModeProvider';
import { AuthProvider } from '@/app/AuthProvider';
import { PreferencesProvider } from '@/app/PreferencesProvider';
import { queryClient } from '@/app/queryClient';
import { ThemeProvider } from '@/app/ThemeProvider';

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <PreferencesProvider>
        <QueryClientProvider client={queryClient}>
          <ApiModeProvider>
            <AuthProvider>{children}</AuthProvider>
          </ApiModeProvider>
        </QueryClientProvider>
      </PreferencesProvider>
    </ThemeProvider>
  );
}
