import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export type DateFormat = 'short' | 'long';
export type UnitSystem = 'binary' | 'decimal';
export type Density = 'comfortable' | 'compact';

export interface Preferences {
  dateFormat: DateFormat;
  units: UnitSystem;
  density: Density;
}

interface PreferencesContextValue extends Preferences {
  update: <K extends keyof Preferences>(key: K, value: Preferences[K]) => void;
}

const PreferencesContext = createContext<PreferencesContextValue | null>(null);

const DEFAULTS: Preferences = {
  dateFormat: 'short',
  units: 'binary',
  density: 'comfortable',
};

function readPreferences(): Preferences {
  try {
    return {
      dateFormat: localStorage.getItem('bs-date-format') === 'long' ? 'long' : 'short',
      units: localStorage.getItem('bs-units') === 'decimal' ? 'decimal' : 'binary',
      density: localStorage.getItem('bs-density') === 'compact' ? 'compact' : 'comfortable',
    };
  } catch {
    return DEFAULTS;
  }
}

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [preferences, setPreferences] = useState<Preferences>(readPreferences);

  useEffect(() => {
    document.documentElement.dataset.density = preferences.density;
    try {
      localStorage.setItem('bs-date-format', preferences.dateFormat);
      localStorage.setItem('bs-units', preferences.units);
      localStorage.setItem('bs-density', preferences.density);
    } catch {
      // Las preferencias siguen vigentes durante la sesión.
    }
  }, [preferences]);

  const update = useCallback<PreferencesContextValue['update']>((key, value) => {
    setPreferences((current) => ({ ...current, [key]: value }));
  }, []);

  const value = useMemo<PreferencesContextValue>(
    () => ({ ...preferences, update }),
    [preferences, update],
  );

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesContextValue {
  const context = useContext(PreferencesContext);
  if (!context) throw new Error('usePreferences debe usarse dentro de PreferencesProvider');
  return context;
}
