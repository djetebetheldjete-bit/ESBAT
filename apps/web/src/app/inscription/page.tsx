import type { Metadata } from "next";
import AuthForm from "@/components/AuthForm";

export const metadata: Metadata = { title: "Créer un compte" };

export default function Page() {
  return <AuthForm mode="register" />;
}
