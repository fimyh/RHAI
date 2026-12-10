"use client";

import { useEffect, useState } from "react";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
} from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useLanguage, type Locale } from "@/lib/i18n";

const THEME_KEY = "rhai:theme";

export default function Page() {
  const [dark, setDark] = useState(false);
  const { locale, setLocale, t } = useLanguage();

  useEffect(() => {
    let isDark = false;
    try {
      isDark = localStorage.getItem(THEME_KEY) === "dark";
    } catch {
      // Storage can be unavailable; keep the default light theme.
    }
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  function handleThemeChange(checked: boolean) {
    setDark(checked);
    document.documentElement.classList.toggle("dark", checked);
    try {
      localStorage.setItem(THEME_KEY, checked ? "dark" : "light");
    } catch {
      // Keep the in-memory theme if storage is unavailable.
    }
  }

  return (
    <div className="flex w-full px-6 pt-4 pb-10">
      <Card className="max-w-md">
        <CardHeader>
          <CardTitle>{t("settings")}</CardTitle>
          <CardDescription>{t("appPreferences")}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          <Field orientation="horizontal">
            <Checkbox
              id="dark-mode"
              checked={dark}
              onCheckedChange={handleThemeChange}
            />
            <FieldContent>
              <FieldLabel htmlFor="dark-mode">{t("darkMode")}</FieldLabel>
              <FieldDescription>{t("darkModeDesc")}</FieldDescription>
            </FieldContent>
          </Field>

          <div className="space-y-2">
            <Label htmlFor="language">{t("language")}</Label>
            <Select value={locale} onValueChange={(v: string | null) => v && setLocale(v as Locale)}>
              <SelectTrigger id="language">
                <SelectValue placeholder={t("language")} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="en">English</SelectItem>
                <SelectItem value="fr">Français</SelectItem>
              </SelectContent>
            </Select>
            <p className="text-sm text-muted-foreground">{t("languageDesc")}</p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
