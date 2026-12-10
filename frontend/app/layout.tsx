import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Geist } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import { LanguageProvider } from "@/lib/i18n";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

const geist = Geist({subsets:['latin'],variable:'--font-sans'});

export const metadata: Metadata = {
  title: "RHAI",
  description: "Upload a CV PDF and follow its conversion status.",
};

function RootLayoutContent({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      className={cn("font-sans", geist.variable)}
      suppressHydrationWarning
    >
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `(function(){try{if(localStorage.getItem("rhai:theme")==="dark")document.documentElement.classList.add("dark")}catch(e){}})()`,
          }}
        />
      </head>
      <body className="min-h-screen antialiased">
        <TooltipProvider>
          <LanguageProvider>
            <AppShell>{children}</AppShell>
          </LanguageProvider>
        </TooltipProvider>
        <Toaster />
      </body>
    </html>
  );
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return <RootLayoutContent>{children}</RootLayoutContent>;
}