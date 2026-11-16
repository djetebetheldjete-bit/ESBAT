import type { Metadata } from "next";
import Landing from "@/components/Landing";

export const metadata: Metadata = { title: { absolute: "TAXONOMIA AI — identifier la vie marine, preuve après preuve" } };

export default function Home() {
  return <Landing />;
}
