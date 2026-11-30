import type { Metadata } from "next";
import { AppConnectedNotice } from "@/components/apps/app-connected-notice";

export const metadata: Metadata = { title: "Connection finished" };

/** Where an app's sign-in page sends the user back to. The window that opened it picks up the new status by itself. */
export default async function AppConnectedPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { status } = await searchParams;
  return <AppConnectedNotice failed={status === "failed" || status === "error"} />;
}
