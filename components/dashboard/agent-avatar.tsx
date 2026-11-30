import type { ReactNode } from "react";
import { DEFAULT_AGENT_AVATAR, isAgentAvatarKey, type AgentAvatarKey } from "@/lib/agent-options";
import { dashboardColor } from "@/lib/dashboard-options";
import { cn } from "@/lib/utils";

/** Fixed accents, so every character keeps its personality on any tile color. */
const INK = "#1b2240";
const GOLD = "#fcd34d";
const PINK = "#fb7185";

/** Tinted white for shading; `currentColor` follows the agent's color. */
const shade = { fill: "currentColor", fillOpacity: 0.2 };

/**
 * Full-bleed character portraits on a 48x48 grid, cropped by the tile at the bottom.
 * Big silhouettes carry each one at sidebar size; props and small details show up larger.
 */
const ART: Record<AgentAvatarKey, ReactNode> = {
  // Robot with a light-bulb antenna and a happy screen face.
  bot: (
    <>
      <rect x="13" y="40" width="22" height="14" rx="5" fill="#fff" fillOpacity=".75" />
      <path d="M24 13V8" stroke="#fff" strokeWidth="2.4" />
      <circle cx="24" cy="6.5" r="3.5" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <rect x="5" y="21" width="6" height="11" rx="3" fill="#fff" fillOpacity=".75" />
      <rect x="37" y="21" width="6" height="11" rx="3" fill="#fff" fillOpacity=".75" />
      <rect x="8" y="12" width="32" height="27" rx="10" fill="#fff" />
      <rect x="12" y="16" width="24" height="17" rx="7" fill={INK} />
      <path
        d="M16 25q2.75-4 5.5 0M26.5 25q2.75-4 5.5 0"
        stroke={GOLD}
        strokeWidth="2.6"
        strokeLinecap="round"
        fill="none"
      />
      <path d="M21 28q3 2 6 0" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" fill="none" />
    </>
  ),
  // Astronaut with a mirrored visor.
  visor: (
    <>
      <path d="M7 50q0-11 17-11t17 11Z" fill="#fff" fillOpacity=".75" />
      <path d="M38 6.5 39 9l2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1Z" fill="#fff" />
      <circle cx="9" cy="10" r="1.3" fill="#fff" />
      <rect x="4" y="19" width="5" height="12" rx="2.5" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <rect x="39" y="19" width="5" height="12" rx="2.5" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <circle cx="24" cy="25" r="17" fill="#fff" />
      <rect x="11" y="16" width="26" height="19" rx="9.5" fill={INK} />
      <path d="M16 29 25 19h5L20 31q-2.5 0-4-2Z" fill="#fff" fillOpacity=".28" />
      <circle cx="31" cy="27" r="1.6" fill={GOLD} />
      <path d="M17 11.5q7-3.5 14 0" stroke="currentColor" strokeOpacity=".35" strokeWidth="2.4" strokeLinecap="round" fill="none" />
    </>
  ),
  // Sun in sunglasses.
  joy: (
    <>
      <g stroke="#fff" strokeWidth="3.4" strokeLinecap="round">
        <path d="M24 3.5v4M24 40.5v4M3.5 24h4M40.5 24h4M9.5 9.5l2.9 2.9M35.6 35.6l2.9 2.9M38.5 9.5l-2.9 2.9M12.4 35.6l-2.9 2.9" />
      </g>
      <circle cx="24" cy="24" r="14.5" fill={GOLD} stroke="#fff" strokeWidth="2.4" />
      <path d="M11 20.5h26v2.2h-1.2q-.4 6-5.3 6-5 0-5.4-6h-2.2q-.4 6-5.4 6-4.9 0-5.3-6H11Z" fill={INK} />
      <path d="M15 23.5l3-1.5M28.5 23.5l3-1.5" stroke="#fff" strokeOpacity=".7" strokeWidth="1.4" strokeLinecap="round" />
      <path d="M18 31.5q6 5 12 0" stroke={INK} strokeWidth="2.4" strokeLinecap="round" fill="none" />
    </>
  ),
  // Cat with an eye patch marking, wearing headphones.
  cat: (
    <>
      <path d="M8 50q0-9 16-9t16 9Z" fill="#fff" fillOpacity=".75" />
      <path d="M12 24 13.5 10 24 15l10.5-5L36 24Z" fill="#fff" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />
      <path d="M15.5 14.5 16 19l4-2.5ZM32.5 14.5 32 19l-4-2.5Z" fill={PINK} stroke={PINK} strokeLinejoin="round" />
      <ellipse cx="24" cy="28" rx="16.5" ry="14.5" fill="#fff" />
      <ellipse cx="31" cy="25.5" rx="7" ry="7.5" {...shade} />
      <path d="M6.5 26Q7 3.5 24 3.5T41.5 26" stroke={INK} strokeWidth="2.8" fill="none" strokeLinecap="round" />
      <rect x="3" y="22" width="7" height="13" rx="3.5" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <rect x="38" y="22" width="7" height="13" rx="3.5" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <ellipse cx="17.5" cy="26" rx="3" ry="3.6" fill={INK} />
      <ellipse cx="30.5" cy="26" rx="3" ry="3.6" fill={INK} />
      <circle cx="18.5" cy="24.8" r="1.1" fill="#fff" />
      <circle cx="31.5" cy="24.8" r="1.1" fill="#fff" />
      <path d="M22.5 31h3L24 33Z" fill={PINK} stroke={PINK} strokeLinejoin="round" />
      <path d="M20.5 35q1.8 1.6 3.5-.3 1.7 1.9 3.5.3" stroke={INK} strokeWidth="1.7" strokeLinecap="round" fill="none" />
    </>
  ),
  // Dapper bear with a bow tie.
  bear: (
    <>
      <path d="M6 52q0-13 18-13t18 13Z" fill="#fff" fillOpacity=".75" />
      <circle cx="11" cy="11.5" r="6.5" fill="#fff" />
      <circle cx="37" cy="11.5" r="6.5" fill="#fff" />
      <circle cx="11" cy="11.5" r="3" {...shade} />
      <circle cx="37" cy="11.5" r="3" {...shade} />
      <circle cx="24" cy="22" r="16" fill="#fff" />
      <circle cx="17.5" cy="19" r="2.5" fill={INK} />
      <circle cx="30.5" cy="19" r="2.5" fill={INK} />
      <circle cx="18.3" cy="18.2" r=".9" fill="#fff" />
      <circle cx="31.3" cy="18.2" r=".9" fill="#fff" />
      <circle cx="12.5" cy="24" r="2.5" fill={PINK} fillOpacity=".45" />
      <circle cx="35.5" cy="24" r="2.5" fill={PINK} fillOpacity=".45" />
      <ellipse cx="24" cy="27" rx="7" ry="5.5" {...shade} />
      <ellipse cx="24" cy="25.2" rx="2.8" ry="2" fill={INK} />
      <path d="M21 29.5q3 2 6 0" stroke={INK} strokeWidth="1.7" strokeLinecap="round" fill="none" />
      <path d="M24 42.5 15 38v9ZM24 42.5 33 38v9Z" fill={GOLD} stroke={GOLD} strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx="24" cy="42.5" r="2.6" fill={INK} />
    </>
  ),
  // Aviator bunny: one floppy ear, goggles up, buck teeth.
  bunny: (
    <>
      <path d="M9 52q0-12 15-12t15 12Z" fill="#fff" fillOpacity=".75" />
      <path d="M13 20V6a4.5 4.5 0 0 1 9 0V20Z" fill="#fff" />
      <path d="M16 18V7a1.5 1.5 0 0 1 3 0V18Z" fill={PINK} fillOpacity=".65" />
      <path d="M30 20V10.5q0-5.5 5-5.5 5 0 5 6v2.5" stroke="#fff" strokeWidth="8.5" strokeLinecap="round" fill="none" />
      <circle cx="24" cy="27" r="15" fill="#fff" />
      <path d="M9.3 23Q24 15 38.7 23" stroke={INK} strokeWidth="2.4" fill="none" />
      <circle cx="17.5" cy="19.5" r="5" fill={GOLD} stroke={INK} strokeWidth="2.4" />
      <circle cx="30.5" cy="19.5" r="5" fill={GOLD} stroke={INK} strokeWidth="2.4" />
      <path d="M15 19.5q.8-2.5 3-2.8M28 19.5q.8-2.5 3-2.8" stroke="#fff" strokeWidth="1.4" strokeLinecap="round" fill="none" />
      <circle cx="17.5" cy="29" r="2.2" fill={INK} />
      <circle cx="30.5" cy="29" r="2.2" fill={INK} />
      <path d="M22.3 31.5h3.4L24 33.5Z" fill={PINK} stroke={PINK} strokeLinejoin="round" />
      <rect x="21.2" y="35" width="5.6" height="4.6" rx="1.2" fill="#fff" stroke={INK} strokeWidth="1.4" />
      <path d="M24 35v4.6" stroke={INK} strokeWidth="1.2" />
    </>
  ),
  // Professor owl in a mortarboard and round glasses.
  owl: (
    <>
      <path d="M9 19q0-5 5-5h20q5 0 5 5v33H9Z" fill="#fff" />
      <path d="M15 42q3 3 6 0 3 3 6 0 3 3 6 0M18 47q3 3 6 0 3 3 6 0" stroke="currentColor" strokeOpacity=".4" strokeWidth="2" strokeLinecap="round" fill="none" />
      <path d="M24 3 44 11 24 19 4 11Z" fill={INK} stroke={INK} strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M14 15v3q10 4 20 0v-3" fill={INK} />
      <path d="M38.5 12.5V21" stroke={GOLD} strokeWidth="1.8" strokeLinecap="round" />
      <circle cx="38.5" cy="23" r="2.2" fill={GOLD} stroke="#fff" />
      <circle cx="16.5" cy="28" r="7" {...shade} />
      <circle cx="31.5" cy="28" r="7" {...shade} />
      <circle cx="16.5" cy="28" r="7" fill="none" stroke={INK} strokeWidth="2.2" />
      <circle cx="31.5" cy="28" r="7" fill="none" stroke={INK} strokeWidth="2.2" />
      <circle cx="17" cy="28" r="3.2" fill={INK} />
      <circle cx="31" cy="28" r="3.2" fill={INK} />
      <circle cx="18.1" cy="26.9" r="1.1" fill="#fff" />
      <circle cx="32.1" cy="26.9" r="1.1" fill="#fff" />
      <path d="M21.5 34.5h5L24 38.5Z" fill={GOLD} stroke={GOLD} strokeLinejoin="round" />
    </>
  ),
  // Cheeky ghost: winking, tongue out, tiny crown.
  ghost: (
    <>
      <path d="M41 13.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8ZM6.5 22l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4L4.5 24l1.4-.6Z" fill="#fff" />
      <path d="M8.5 26a15.5 15.5 0 0 1 31 0v19q-3.9 4-7.75 0T24 45q-3.9 4-7.75 0T8.5 45Z" fill="#fff" />
      <path d="M17 11.5 15.8 3.5l4.7 3.5L24 2l3.5 5 4.7-3.5-1.2 8q-7-2.5-14 0Z" fill={GOLD} stroke="#fff" strokeWidth="1.4" strokeLinejoin="round" />
      <ellipse cx="17.5" cy="23.5" rx="3" ry="3.8" fill={INK} />
      <circle cx="18.6" cy="22" r="1.1" fill="#fff" />
      <path d="M27 23.5q3.5-3 7 0" stroke={INK} strokeWidth="2.6" strokeLinecap="round" fill="none" />
      <circle cx="12.8" cy="29" r="2.4" fill={PINK} fillOpacity=".45" />
      <circle cx="35.2" cy="29" r="2.4" fill={PINK} fillOpacity=".45" />
      <path d="M18.5 30h11q-1 5.5-5.5 5.5T18.5 30Z" fill={INK} />
      <path d="M21.5 33.2h5v3.3a2.5 2.5 0 0 1-5 0Z" fill={PINK} />
    </>
  ),
  // Sleepy storm cloud with a lightning bolt.
  cloud: (
    <>
      <path d="M26.5 29 18.5 39.5H24L20 47l11-11h-6l4-7Z" fill={GOLD} stroke="#fff" strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M10.5 36c-1.8 2.6-2.6 3.9-2.6 5a2.6 2.6 0 0 0 5.2 0c0-1.1-.8-2.4-2.6-5ZM37.5 36c-1.8 2.6-2.6 3.9-2.6 5a2.6 2.6 0 0 0 5.2 0c0-1.1-.8-2.4-2.6-5Z" fill="#fff" />
      <path d="M12 33a9 9 0 0 1-1.5-17.9 13 13 0 0 1 25-1.3A9.8 9.8 0 0 1 37 33Z" fill="#fff" />
      <path d="M12 33a9 9 0 0 1-8.8-7q7.8 3 15 1.8 11 3 28-1.8A9.8 9.8 0 0 1 37 33Z" {...shade} />
      <path d="M14.5 20.5q2.75 2.8 5.5 0M27 20.5q2.75 2.8 5.5 0" stroke={INK} strokeWidth="2.4" strokeLinecap="round" fill="none" />
      <circle cx="12.5" cy="25" r="2.2" fill={PINK} fillOpacity=".5" />
      <circle cx="35" cy="25" r="2.2" fill={PINK} fillOpacity=".5" />
      <ellipse cx="23.3" cy="26" rx="2" ry="2.4" fill={INK} />
    </>
  ),
  // Three-eyed alien with antennae.
  alien: (
    <>
      <path d="M11 50q0-8 13-8t13 8Z" fill="#fff" fillOpacity=".75" />
      <path d="M17 12Q15 7 11 6M31 12q2-5 6-6" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" fill="none" />
      <circle cx="10" cy="5.5" r="3" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <circle cx="38" cy="5.5" r="3" fill={GOLD} stroke="#fff" strokeWidth="1.4" />
      <path d="M8 25.5 2.5 21.5q-.5 7 7 9.5ZM40 25.5l5.5-4q.5 7-7 9.5Z" fill="#fff" />
      <path d="M24 9.5c10 0 17 7 17 15.5 0 10-10.5 19-17 19S7 35 7 25c0-8.5 7-15.5 17-15.5Z" fill="#fff" />
      <circle cx="24" cy="17.5" r="3.2" fill={INK} />
      <circle cx="25" cy="16.5" r="1" fill="#fff" />
      <ellipse cx="15.5" cy="26" rx="4.2" ry="5.2" transform="rotate(22 15.5 26)" fill={INK} />
      <ellipse cx="32.5" cy="26" rx="4.2" ry="5.2" transform="rotate(-22 32.5 26)" fill={INK} />
      <circle cx="16.5" cy="24" r="1.5" fill="#fff" />
      <circle cx="33.5" cy="24" r="1.5" fill="#fff" />
      <path d="M19 35q5 3.5 10 0" stroke={INK} strokeWidth="2" strokeLinecap="round" fill="none" />
    </>
  ),
};

/**
 * An agent's avatar: a gradient tile in the agent's color with the artwork on top.
 * Size it through `className` (size-* and rounded-*); the artwork scales with the tile.
 */
export function AgentAvatar({
  avatar,
  color,
  className,
}: {
  avatar: string;
  color: string;
  className?: string;
}) {
  const c = dashboardColor(color);
  const art = ART[isAgentAvatarKey(avatar) ? avatar : DEFAULT_AGENT_AVATAR];
  return (
    <span
      aria-hidden
      className={cn(
        "block size-6 shrink-0 overflow-hidden rounded-lg bg-gradient-to-br shadow-sm",
        c.tile,
        c.text,
        className,
      )}
    >
      {/* size-full! overrides the [&_svg]:size-4 that sidebar and menu buttons apply. */}
      <svg viewBox="0 0 48 48" className="size-full!">
        <circle cx="24" cy="24" r="22" fill="#fff" fillOpacity=".14" />
        {art}
      </svg>
    </span>
  );
}
