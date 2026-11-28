/** Which language the interface is in, and who decides.
 *
 *  The account's own `language` is the default, because a Macedonian
 *  party's account is already set to `mk` and nobody should have to
 *  find a setting to read their own dashboard in their own language.
 *  A chosen language overrides it and is remembered per browser: one
 *  of this product's accounts is an Albanian-speaking party whose
 *  staff may prefer the interface in Albanian while the account is
 *  configured for Macedonian drafts, and those are different
 *  questions.
 */

import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";

import {
  dayLabel,
  formatCount,
  isLanguage,
  timeLabel,
  translate,
  type Language,
} from "./i18n";

const STORAGE_KEY = "newsintel_language";

type LanguageValue = {
  language: Language;
  setLanguage: (next: Language) => void;
  /** Chosen by hand rather than inherited from the account. */
  isChosen: boolean;
  t: (key: string, vars?: Record<string, string | number>) => string;
  day: (date: Date) => string;
  time: (date: Date) => string;
  count: (value: number) => string;
};

const LanguageContext = createContext<LanguageValue | undefined>(undefined);

function storedLanguage(): Language | undefined {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return isLanguage(saved) ? saved : undefined;
  } catch {
    // Private windows and blocked site data. The account's own
    // language still works; only the override is lost.
    return undefined;
  }
}

/** Resolve the language and build the helpers.
 *
 *  Split from the provider because App renders the provider and also
 *  needs the translator itself -- for the navigation labels, which
 *  sit in the shell around the provider's children. Calling the hook
 *  there and handing the same value to the provider keeps one
 *  implementation instead of two that can disagree.
 */
export function useLanguageState(accountLanguage?: string | null): LanguageValue {
  const [chosen, setChosen] = useState<Language | undefined>(storedLanguage);
  const inherited: Language = isLanguage(accountLanguage) ? accountLanguage : "en";
  const language = chosen ?? inherited;

  const setLanguage = useCallback((next: Language) => {
    setChosen(next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Not remembering the choice is better than failing to make it.
    }
  }, []);

  const value = useMemo<LanguageValue>(() => ({
    language,
    setLanguage,
    isChosen: chosen !== undefined,
    t: (key, vars) => translate(language, key, vars),
    day: (date: Date) => dayLabel(language, date),
    time: (date: Date) => timeLabel(language, date),
    count: (amount: number) => formatCount(language, amount),
  }), [language, setLanguage, chosen]);

  return value;
}


export function LanguageProvider({
  value,
  children,
}: {
  value: LanguageValue;
  children: ReactNode;
}) {
  return (
    <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
  );
}

export function useLanguage(): LanguageValue {
  const value = useContext(LanguageContext);
  if (!value) {
    throw new Error("useLanguage must be used inside a LanguageProvider");
  }
  return value;
}
