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

const THEME_KEY = "rhai:theme";

export default function Page() {
  const [dark, setDark] = useState(false);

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
          <CardTitle>Settings</CardTitle>
          <CardDescription>Application preferences.</CardDescription>
        </CardHeader>
        <CardContent>
          <Field orientation="horizontal">
            <Checkbox
              id="dark-mode"
              checked={dark}
              onCheckedChange={handleThemeChange}
            />
            <FieldContent>
              <FieldLabel htmlFor="dark-mode">Dark mode</FieldLabel>
              <FieldDescription>
                Use a dark theme throughout the app.
              </FieldDescription>
            </FieldContent>
          </Field>
        </CardContent>
      </Card>
    </div>
  );
}
