"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { AppConnection } from "@/lib/apps/catalog";

const POLL_MS = 2_500;
const GIVE_UP_MS = 5 * 60 * 1000;

export type ConnectState =
  | { phase: "idle" }
  | { phase: "starting" }
  /** The sign-in page is open somewhere. `url` reopens it if a popup blocker stopped it. */
  | { phase: "waiting"; url: string; blocked: boolean }
  | { phase: "connected" }
  | { phase: "error"; message: string };

async function readError(response: Response | undefined, fallback: string) {
  if (!response) return "We couldn't reach the server. Check your connection and try again.";
  const body: { error?: string } = await response.json().catch(() => ({}));
  return body.error ?? fallback;
}

export async function fetchAppConnection(slug: string): Promise<AppConnection | undefined> {
  const response = await fetch(`/api/apps/${slug}`, { cache: "no-store" }).catch(() => undefined);
  if (!response?.ok) return undefined;
  const body: { connection: AppConnection } = await response.json();
  return body.connection;
}

/**
 * Connecting opens the app's sign-in page in its own window, then watches for the connection to appear.
 * It polls rather than listening for the window: once it reaches another site, a window's state can't be trusted,
 * and a person might finish on another device. A failed poll isn't fatal, so it just tries again.
 */
export function useAppConnect(slug: string, onConnected?: (connection: AppConnection) => void) {
  const [state, setState] = useState<ConnectState>({ phase: "idle" });
  const stop = useRef<() => void>(undefined);
  const latestOnConnected = useRef(onConnected);
  useEffect(() => {
    latestOnConnected.current = onConnected;
  });
  useEffect(() => () => stop.current?.(), []);

  const watch = useCallback(() => {
    stop.current?.();
    const deadline = Date.now() + GIVE_UP_MS;
    let checking = false;
    const check = async () => {
      if (checking) return;
      checking = true;
      const connection = await fetchAppConnection(slug);
      checking = false;
      if (connection?.status === "connected") {
        stop.current?.();
        setState({ phase: "connected" });
        latestOnConnected.current?.(connection);
      } else if (Date.now() > deadline) {
        stop.current?.();
        setState({ phase: "error", message: "We didn't see the connection finish. Please try again." });
      }
    };
    const timer = setInterval(check, POLL_MS);
    window.addEventListener("focus", check);
    stop.current = () => {
      clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [slug]);

  const connect = useCallback(async () => {
    // Browsers only allow a new window during the click, so open it now and point it at the page once we have the address.
    const popup = window.open("", "_blank", "popup,width=560,height=720");
    setState({ phase: "starting" });

    const response = await fetch(`/api/apps/${slug}`, { method: "POST" }).catch(() => undefined);
    if (!response?.ok) {
      popup?.close();
      setState({ phase: "error", message: await readError(response, "We couldn't start connecting. Please try again.") });
      return;
    }
    const { redirectUrl }: { redirectUrl: string } = await response.json();
    if (popup) {
      popup.opener = null;
      popup.location.href = redirectUrl;
    }
    setState({ phase: "waiting", url: redirectUrl, blocked: !popup });
    watch();
  }, [slug, watch]);

  const cancel = useCallback(() => {
    stop.current?.();
    setState({ phase: "idle" });
  }, []);

  return { state, connect, cancel };
}
