import type { Metadata, Viewport } from "next";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "TAXONOMIA AI — laboratoire de biodiversité marine", template: "%s · TAXONOMIA AI" },
  description:
    "Laboratoire numérique d’identification, de classification et d’étude de la biodiversité marine, connecté aux bases scientifiques WoRMS et OBIS.",
};

export const viewport: Viewport = { themeColor: "#020b18", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
