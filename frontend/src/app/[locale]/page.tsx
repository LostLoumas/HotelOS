import { redirect } from "@/i18n/navigation";

// The public hotel website arrives in Phase 3.
export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  redirect({ href: "/dashboard", locale });
}
