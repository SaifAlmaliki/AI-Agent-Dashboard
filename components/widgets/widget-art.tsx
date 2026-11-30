import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { WidgetIllustration } from "@/lib/widgets/spec";

const BLUE = "#38bdf8";
const DEEP = "#2563eb";
const INDIGO = "#6366f1";
const VIOLET = "#a78bfa";
const PINK = "#f472b6";
const RED = "#ef4444";
const ORANGE = "#fb923c";
const GOLD = "#fbbf24";
const YELLOW = "#fde047";
const GREEN = "#34d399";
const LEAF = "#16a34a";
const WHITE = "#f8fafc";
const INK = "#1e293b";
const SKIN = "#fdba74";

/** A soft color behind the drawing, which is what lets the same art sit on a white, bright or dark card. Never outlined. */
const Blob = ({ color }: { color: string }) => <path stroke="none" fill={color} fillOpacity={0.3} d="M60 8c17-2 33 6 42 20s11 33 3 49-24 31-43 33-38-6-48-22S2 53 10 36 43 10 60 8z" />;

const Spark = ({ x, y, size = 6, color = YELLOW }: { x: number; y: number; size?: number; color?: string }) => (
  <path stroke="none" fill={color} d={`M${x} ${y - size}Q${x + size * 0.2} ${y - size * 0.2} ${x + size} ${y}Q${x + size * 0.2} ${y + size * 0.2} ${x} ${y + size}Q${x - size * 0.2} ${y + size * 0.2} ${x - size} ${y}Q${x - size * 0.2} ${y - size * 0.2} ${x} ${y - size}Z`} />
);

const Coin = ({ x, y, r, label }: { x: number; y: number; r: number; label: string }) => (
  <g>
    <circle cx={x} cy={y} r={r} fill={GOLD} />
    <circle cx={x} cy={y} r={r * 0.74} fill={YELLOW} stroke="none" />
    <text x={x} y={y + r * 0.36} textAnchor="middle" fontSize={r} fontWeight={800} fill="#b45309" stroke="none" fontFamily="system-ui, sans-serif">
      {label}
    </text>
  </g>
);

const CoinStack = ({ x, base, count }: { x: number; base: number; count: number }) => (
  <g>
    {Array.from({ length: count }, (_, index) => (
      <rect key={index} x={x} y={base - (index + 1) * 8} width={30} height={8} rx={3} fill={index % 2 ? YELLOW : GOLD} />
    ))}
  </g>
);

const ART: Record<WidgetIllustration, ReactNode> = {
  rocket: (
    <>
      <Blob color={INDIGO} />
      <Spark x={20} y={32} color={GOLD} />
      <Spark x={100} y={92} size={5} color={PINK} />
      <Spark x={28} y={92} size={4} color={BLUE} />
      <g transform="rotate(38 60 60)">
        <path d="M60 108c-8-7-11-15-11-25h22c0 10-3 18-11 25z" fill={ORANGE} />
        <path stroke="none" d="M60 98c-4-5-5-9-5-15h10c0 6-1 10-5 15z" fill={YELLOW} />
        <path d="M43 60 29 77v12l17-7z" fill={RED} />
        <path d="M77 60l14 17v12l-17-7z" fill={RED} />
        <path d="M60 12c14 10 20 28 20 45 0 9-2 19-4 26H44c-2-7-4-17-4-26 0-17 6-35 20-45z" fill={WHITE} />
        <path d="M60 12c6 4.500 11 10.500 14 18H46c3-7.500 8-13.500 14-18z" fill={RED} />
        <circle cx={60} cy={51} r={10} fill={BLUE} />
        <circle cx={60} cy={51} r={10} fill="none" stroke={INK} strokeWidth={3} />
        <path stroke="none" d="M55 47a7 7 0 0 1 6-3v3a4 4 0 0 0-3 2z" fill={WHITE} />
      </g>
    </>
  ),
  growth: (
    <>
      <Blob color={GREEN} />
      <rect x={18} y={74} width={16} height={30} rx={4} fill={BLUE} />
      <rect x={40} y={60} width={16} height={44} rx={4} fill={VIOLET} />
      <rect x={62} y={46} width={16} height={58} rx={4} fill={PINK} />
      <rect x={84} y={30} width={16} height={74} rx={4} fill={GOLD} />
      <path d="M16 58 42 40l16 8 30-30" fill="none" stroke={LEAF} strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
      <path d="M74 14h18v18z" fill={LEAF} stroke={LEAF} strokeWidth={3} strokeLinejoin="round" />
      <Spark x={24} y={24} color={GOLD} />
    </>
  ),
  coins: (
    <>
      <Blob color={GOLD} />
      <CoinStack x={14} base={104} count={4} />
      <CoinStack x={76} base={104} count={6} />
      <Coin x={60} y={58} r={27} label="$" />
      <Spark x={30} y={30} color={PINK} />
      <Spark x={98} y={32} size={5} color={BLUE} />
    </>
  ),
  crypto: (
    <>
      <Blob color={ORANGE} />
      <circle cx={60} cy={60} r={38} fill={ORANGE} />
      <circle cx={60} cy={60} r={29} fill="#f97316" stroke="none" />
      <text x={60} y={75} textAnchor="middle" fontSize={44} fontWeight={800} fill={WHITE} stroke="none" fontFamily="system-ui, sans-serif">
        ₿
      </text>
      <circle cx={18} cy={32} r={6} fill={VIOLET} />
      <circle cx={103} cy={88} r={7} fill={BLUE} />
      <path d="M18 32 34 42M103 88 88 80" fill="none" stroke={INK} strokeOpacity={0.35} strokeWidth={2} />
      <Spark x={98} y={26} color={YELLOW} />
    </>
  ),
  weather: (
    <>
      <Blob color={BLUE} />
      <g stroke={ORANGE} strokeWidth={5} strokeLinecap="round">
        <path d="M46 10v9M15 41h9M24 19l6 6M68 19l-6 6M24 63l6-6" />
      </g>
      <circle cx={46} cy={41} r={20} fill={GOLD} />
      <path d="M36 98a19 19 0 0 1-2-38 25 25 0 0 1 47-5 21 21 0 0 1 9 43z" fill={WHITE} />
      <path d="M46 106l-3 7M64 106l-3 7M82 106l-3 7" fill="none" stroke={DEEP} strokeWidth={4} strokeLinecap="round" />
    </>
  ),
  globe: (
    <>
      <Blob color={VIOLET} />
      <circle cx={58} cy={62} r={38} fill={BLUE} />
      <path stroke="none" fill={GREEN} d="M36 36c8-5 18-7 26-5 3 6-3 9-8 11-3 6 3 9-1 14-7 3-9 9-15 7-5-3-12-5-16-6 0-8 6-16 14-21zM66 62c7-3 14-2 22 0 5 3 7 6 5 11-3 9-10 17-19 19-4-5-1-10-4-14-5-5-7-11-4-16z" />
      <circle cx={58} cy={62} r={38} fill="none" stroke={INK} strokeOpacity={0.2} strokeWidth={2} />
      <path d="M14 96C40 96 88 66 106 22" fill="none" stroke={WHITE} strokeWidth={3} strokeDasharray="2 7" strokeLinecap="round" />
      <path d="M92 24l20-12-7 22-5-7z" fill={RED} />
      <Spark x={20} y={24} color={GOLD} />
    </>
  ),
  mail: (
    <>
      <Blob color={PINK} />
      <rect x={14} y={36} width={84} height={62} rx={9} fill={WHITE} />
      <path d="M16 90 45 64m51 26L67 64" fill="none" stroke={BLUE} strokeWidth={4} strokeLinecap="round" />
      <path d="M15 41c0-3 2-5 5-5h72c3 0 5 2 5 5L62 70c-3 3-8 3-11 0z" fill={INDIGO} />
      <circle cx={95} cy={36} r={15} fill={RED} />
      <text x={95} y={42} textAnchor="middle" fontSize={17} fontWeight={800} fill={WHITE} stroke="none" fontFamily="system-ui, sans-serif">
        1
      </text>
      <Spark x={22} y={22} color={GOLD} />
    </>
  ),
  code: (
    <>
      <Blob color={INDIGO} />
      <rect x={20} y={20} width={80} height={58} rx={7} fill={INK} />
      <rect stroke="none" x={28} y={30} width={22} height={5} rx={2.500} fill={PINK} />
      <rect stroke="none" x={54} y={30} width={16} height={5} rx={2.500} fill={GOLD} />
      <rect stroke="none" x={36} y={41} width={32} height={5} rx={2.500} fill={BLUE} />
      <rect stroke="none" x={36} y={52} width={18} height={5} rx={2.500} fill={GREEN} />
      <rect stroke="none" x={58} y={52} width={24} height={5} rx={2.500} fill={VIOLET} />
      <rect stroke="none" x={28} y={63} width={14} height={5} rx={2.500} fill={PINK} />
      <path d="M10 84h100l-6 12c-1 2-3 3-5 3H21c-2 0-4-1-5-3z" fill="#cbd5e1" />
      <rect stroke="none" x={50} y={84} width={20} height={4} rx={2} fill="#94a3b8" />
      <Spark x={106} y={22} color={GOLD} />
    </>
  ),
  news: (
    <>
      <Blob color={ORANGE} />
      <path d="M86 32h16c2 0 4 2 4 4v54c0 6-4 10-10 10z" fill="#cbd5e1" />
      <rect x={16} y={20} width={76} height={80} rx={7} fill={WHITE} />
      <rect stroke="none" x={25} y={29} width={58} height={9} rx={2} fill={RED} />
      <rect stroke="none" x={25} y={45} width={26} height={24} rx={3} fill={BLUE} />
      <path stroke="none" d="M25 69l9-11 7 7 4-4 6 8z" fill={GREEN} />
      <circle stroke="none" cx={44} cy={51} r={3} fill={YELLOW} />
      <g stroke="none" fill="#94a3b8">
        <rect x={56} y={45} width={27} height={4} rx={2} />
        <rect x={56} y={55} width={27} height={4} rx={2} />
        <rect x={56} y={65} width={20} height={4} rx={2} />
        <rect x={25} y={77} width={58} height={4} rx={2} />
        <rect x={25} y={87} width={42} height={4} rx={2} />
      </g>
    </>
  ),
  trophy: (
    <>
      <Blob color={VIOLET} />
      <path d="M36 28H20c0 22 8 34 24 36M84 28h16c0 22-8 34-24 36" fill="none" stroke={ORANGE} strokeWidth={6} strokeLinecap="round" />
      <path d="M34 16h52v30c0 16-11 28-26 28S34 62 34 46z" fill={GOLD} />
      <path stroke="none" d="M42 22h8v24c0 8 2 13 7 18-9-2-15-9-15-18z" fill={YELLOW} />
      <rect x={53} y={72} width={14} height={14} fill={ORANGE} />
      <rect x={38} y={86} width={44} height={16} rx={4} fill={INDIGO} />
      <path stroke="none" d="m60 28 4.700 9.500 10.500 1.500-7.600 7.400 1.800 10.400-9.400-4.900-9.400 4.900 1.800-10.400-7.600-7.400 10.500-1.500z" fill={WHITE} />
      <Spark x={16} y={14} size={5} color={PINK} />
      <Spark x={104} y={78} color={BLUE} />
    </>
  ),
  health: (
    <>
      <Blob color={RED} />
      <path d="M60 104C24 80 12 62 12 43c0-15 12-27 26-27 9 0 17 5 22 13 5-8 13-13 22-13 14 0 26 12 26 27 0 19-12 37-48 61z" fill="#f43f5e" />
      <path stroke="none" d="M34 25c-8 2-13 9-13 18 0 3 1 6 2 9 1-13 3-21 11-27z" fill={WHITE} fillOpacity={0.5} />
      <path d="M22 60h22l7-15 11 30 8-15h28" fill="none" stroke={WHITE} strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  shopping: (
    <>
      <Blob color={PINK} />
      <path d="M42 44V32a18 18 0 0 1 36 0v12" fill="none" stroke={INK} strokeWidth={6} strokeLinecap="round" />
      <path d="M24 38h72l8 60c1 5-3 9-8 9H24c-5 0-9-4-8-9z" fill={VIOLET} />
      <path stroke="none" d="M18 82c20-9 34 5 52 0 12-4 24-6 35-2l2 18c0 5-5 9-9 9H24c-5 0-8-4-8-9z" fill={INDIGO} />
      <circle cx={42} cy={50} r={4} fill={WHITE} />
      <circle cx={78} cy={50} r={4} fill={WHITE} />
      <path stroke="none" d="m60 58 3.500 7 7.500 1-5.500 5.500 1.500 7.500-7-3.500-7 3.500 1.500-7.500L49 66l7.500-1z" fill={GOLD} />
      <Spark x={106} y={28} color={GOLD} />
    </>
  ),
  target: (
    <>
      <Blob color={BLUE} />
      <circle cx={54} cy={66} r={42} fill={RED} />
      <circle cx={54} cy={66} r={31} fill={WHITE} />
      <circle cx={54} cy={66} r={20} fill={RED} />
      <circle cx={54} cy={66} r={9} fill={WHITE} />
      <path d="M54 66 96 24" fill="none" stroke={INK} strokeWidth={5} strokeLinecap="round" />
      <path d="M90 22l14-14 2 12 12 2-14 14-13-1z" fill={GOLD} />
    </>
  ),
  calendar: (
    <>
      <Blob color={GREEN} />
      <rect x={16} y={24} width={88} height={82} rx={10} fill={WHITE} />
      <path d="M16 34c0-6 4-10 10-10h68c6 0 10 4 10 10v14H16z" fill={RED} />
      <rect x={36} y={14} width={8} height={20} rx={4} fill={INK} />
      <rect x={76} y={14} width={8} height={20} rx={4} fill={INK} />
      <g stroke="none">
        <rect x={28} y={58} width={14} height={13} rx={3} fill={BLUE} />
        <rect x={53} y={58} width={14} height={13} rx={3} fill="#e2e8f0" />
        <rect x={78} y={58} width={14} height={13} rx={3} fill={PINK} />
        <rect x={28} y={80} width={14} height={13} rx={3} fill="#e2e8f0" />
        <rect x={53} y={80} width={14} height={13} rx={3} fill={GOLD} />
        <rect x={78} y={80} width={14} height={13} rx={3} fill="#e2e8f0" />
      </g>
      <circle cx={92} cy={92} r={17} fill={LEAF} />
      <path d="m84 92 6 6 11-12" fill="none" stroke={WHITE} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  team: (
    <>
      <Blob color={INDIGO} />
      <circle cx={28} cy={50} r={12} fill={SKIN} />
      <path d="M8 96c0-16 8-28 20-28s20 12 20 28z" fill={GREEN} />
      <circle cx={92} cy={50} r={12} fill="#b45309" />
      <path d="M72 96c0-16 8-28 20-28s20 12 20 28z" fill={GOLD} />
      <circle cx={60} cy={40} r={16} fill="#fcd9b6" />
      <path d="M44 40c-1-12 7-19 16-19s17 7 16 19c-4-7-9-9-16-9s-12 2-16 9z" fill={INK} />
      <path d="M32 104c0-22 12-38 28-38s28 16 28 38z" fill={PINK} />
      <Spark x={100} y={24} color={GOLD} />
    </>
  ),
  shield: (
    <>
      <Blob color={BLUE} />
      <path d="M60 10 100 24v30c0 26-16 44-40 56-24-12-40-30-40-56V24z" fill={DEEP} />
      <path stroke="none" d="M60 10v100c-24-12-40-30-40-56V24z" fill={BLUE} />
      <path d="m42 58 13 13 24-26" fill="none" stroke={WHITE} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />
      <Spark x={106} y={14} color={GOLD} />
      <Spark x={12} y={84} size={5} color={PINK} />
    </>
  ),
  plant: (
    <>
      <Blob color={GREEN} />
      <path d="M60 78V36" fill="none" stroke={LEAF} strokeWidth={5} strokeLinecap="round" />
      <path d="M60 50C44 50 28 40 24 20c20 0 36 12 36 30z" fill={GREEN} />
      <path d="M60 62c0-20 16-34 38-34-2 22-18 34-38 34z" fill={LEAF} />
      <path d="M60 36c-7-7-7-17 0-26 7 9 7 19 0 26z" fill="#86efac" />
      <path d="M36 76h48l-6 30c-1 2-2 4-5 4H47c-3 0-4-2-5-4z" fill={ORANGE} />
      <rect x={31} y={70} width={58} height={13} rx={4} fill="#ea580c" />
      <Spark x={104} y={70} color={GOLD} />
    </>
  ),
  megaphone: (
    <>
      <Blob color={GOLD} />
      <path d="M34 54 80 24v62L34 66z" fill={RED} />
      <rect x={14} y={48} width={24} height={24} rx={6} fill={INDIGO} />
      <rect x={76} y={18} width={10} height={74} rx={5} fill={INK} />
      <path d="M30 70l8 28c1 3 4 4 7 4h3c3 0 5-3 4-6l-7-22z" fill={VIOLET} />
      <path d="M96 42c5 4 5 22 0 26M104 32c10 8 10 38 0 46" fill="none" stroke={ORANGE} strokeWidth={5} strokeLinecap="round" />
    </>
  ),
  video: (
    <>
      <Blob color={RED} />
      <rect x={12} y={24} width={96} height={66} rx={12} fill={INK} />
      <rect stroke="none" x={18} y={30} width={84} height={54} rx={8} fill={INDIGO} />
      <path stroke="none" d="M18 70c20-12 30 2 48-6 14-6 26-5 36 0v12c0 4-4 8-8 8H26c-4 0-8-4-8-8z" fill={VIOLET} />
      <circle cx={60} cy={56} r={17} fill={RED} />
      <path stroke="none" d="M54 47 71 56 54 65z" fill={WHITE} />
      <rect x={34} y={96} width={52} height={8} rx={4} fill={BLUE} />
      <Spark x={110} y={18} color={GOLD} />
    </>
  ),
  analytics: (
    <>
      <Blob color={VIOLET} />
      <path d="M54 20a40 40 0 1 0 40 40H54z" fill={BLUE} />
      <path d="M54 60H94a40 40 0 0 1-60 34.600z" fill={PINK} />
      <path d="M64 12a38 38 0 0 1 38 38H64z" fill={GOLD} />
      <circle cx={92} cy={92} r={15} fill={WHITE} />
      <circle cx={92} cy={92} r={15} fill="none" stroke={INK} strokeWidth={4} />
      <path d="m103 103 11 11" fill="none" stroke={INK} strokeWidth={6} strokeLinecap="round" />
    </>
  ),
};

/**
 * A colorful picture for a widget's subject. All of it is fixed SVG in this file, so a model only ever picks a name and nothing
 * loads from elsewhere. `outlined` adds the ink outline the Pop style uses, which every shape picks up unless it sets its own.
 */
export function WidgetArt({ name, outlined = false, className }: { name: WidgetIllustration; outlined?: boolean; className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 120 120" className={cn("overflow-visible", className)} stroke={outlined ? "#020617" : "none"} strokeWidth={outlined ? 2.5 : undefined} strokeLinejoin="round">
      {ART[name]}
    </svg>
  );
}
