"use client";

/* Hand-drawn line illustrations (pencil style) for the landing story. */
const S = { fill: "none", stroke: "#3a352d", strokeWidth: 1.7, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
const H = { ...S, strokeWidth: 0.7, opacity: 0.55 }; // hatching

export function Luminaire({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 130" className={className} aria-label="LED street luminaire">
      <path {...S} d="M8,112 C40,96 70,80 96,66" />
      <path {...S} d="M10,118 C42,102 72,86 98,72" />
      <path {...S} d="M96,60 C120,34 170,18 205,30 C214,34 214,46 204,54 C176,76 128,84 100,78 C90,76 88,68 96,60 Z" />
      <path {...S} d="M104,70 C130,72 168,62 196,44" />
      <path {...H} d="M112,58 L150,40 M118,63 L160,44 M126,67 L170,48 M136,70 L182,50 M146,71 L192,52" />
      <ellipse {...S} cx={150} cy={56} rx={34} ry={9} transform="rotate(-18 150 56)" opacity={0.7} />
    </svg>
  );
}

export function ControlGear({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 220 140" className={className} aria-label="LED driver (control gear)">
      <path {...S} d="M40,48 L150,30 L196,54 L86,74 Z" />
      <path {...S} d="M40,48 L40,98 L86,124 L86,74" />
      <path {...S} d="M86,124 L196,104 L196,54" />
      <path {...H} d="M92,80 L190,62 M92,90 L190,72 M92,100 L190,82 M92,110 L190,92" />
      <circle {...S} cx={60} cy={82} r={6} /><circle {...S} cx={66} cy={98} r={5} />
      <path {...S} d="M58,88 C40,110 20,108 12,126" /><path {...S} d="M64,103 C52,124 36,128 22,134" />
      <path {...S} d="M110,44 L160,36" opacity={0.6} />
    </svg>
  );
}

export function PoleSection({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 120 200" className={className} aria-label="Street light pole">
      <path {...S} d="M52,8 L48,160 M68,8 L72,160" />
      <ellipse {...S} cx={60} cy={8} rx={8} ry={3} />
      <path {...H} d="M54,20 L66,14 M54,40 L67,33 M53,60 L68,52 M52,80 L69,71 M51,100 L70,90 M50,120 L71,109 M49,140 L72,128" />
      <path {...S} d="M30,160 L90,160 L96,174 L24,174 Z" />
      <path {...S} d="M24,174 L24,182 L96,182 L96,174" />
      <circle {...S} cx={36} cy={167} r={2} /><circle {...S} cx={84} cy={167} r={2} />
    </svg>
  );
}

export function CableCoil({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 200 150" className={className} aria-label="Wiring cable coil">
      {[0, 1, 2, 3, 4].map((i) => <ellipse key={i} {...S} cx={100 + i * 2} cy={78 - i * 3} rx={70 - i * 3} ry={34 - i * 2} opacity={0.9 - i * 0.1} />)}
      <ellipse {...S} cx={104} cy={72} rx={36} ry={14} />
      <path {...S} d="M170,78 C186,90 190,110 176,124 C168,132 150,134 140,140" />
      <path {...S} d="M40,86 C24,100 14,118 22,134" />
    </svg>
  );
}

export function Foundation({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 200 170" className={className} aria-label="Concrete foundation block">
      <path {...S} d="M40,50 L120,34 L170,56 L90,74 Z" />
      <path {...S} d="M40,50 L40,130 L90,154 L90,74" />
      <path {...S} d="M90,154 L170,136 L170,56" />
      {[[70, 50], [100, 44], [118, 58], [88, 62]].map(([x, y], i) => <path key={i} {...S} d={`M${x},${y} L${x},${y - 22} M${x - 3},${y - 22} L${x + 3},${y - 22}`} />)}
      {Array.from({ length: 26 }).map((_, i) => <circle key={i} cx={46 + ((i * 37) % 120)} cy={80 + ((i * 53) % 66)} r={1.1} fill="#3a352d" opacity={0.45} />)}
      <path {...S} d="M20,158 C60,166 140,166 190,150" opacity={0.5} />
    </svg>
  );
}

export function Laptop({ className = "", children }: { className?: string; children?: React.ReactNode }) {
  return (
    <div className={`relative ${className}`}>
      <svg viewBox="0 0 520 360" className="absolute inset-0 h-full w-full" aria-hidden>
        <path {...S} d="M58,18 C60,14 64,12 70,12 L450,10 C458,10 462,14 462,20 L466,292 L54,294 Z" />
        <path {...S} d="M72,30 L448,28 L450,278 L70,280 Z" opacity={0.7} />
        <path {...S} d="M54,294 L466,292 L512,330 C514,336 508,340 500,340 L20,342 C10,342 6,336 10,330 Z" />
        <path {...S} d="M220,318 L300,318" opacity={0.6} />
        <path {...H} d="M30,332 L490,330" />
      </svg>
      <div className="absolute left-[15.5%] right-[15%] top-[10%] bottom-[23%] overflow-hidden">{children}</div>
    </div>
  );
}

export function TenderPages({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 240 230" className={className} aria-label="Tender document pages">
      <path {...S} d="M20,40 L140,20 L168,196 L48,216 Z" opacity={0.55} />
      <path {...S} d="M36,34 L156,16 L182,192 L62,210 Z" opacity={0.75} />
      <path {...S} fill="#fbf6ea" d="M60,26 L190,14 L206,190 L76,202 Z" />
      <path {...S} d="M92,52 L166,45 M96,64 L160,58" />
      <text x="96" y="82" fontSize="11" fill="#3a352d" transform="rotate(-4 130 80)" fontFamily="Georgia, serif" letterSpacing="1">TECHNICAL</text>
      <text x="92" y="97" fontSize="11" fill="#3a352d" transform="rotate(-4 130 95)" fontFamily="Georgia, serif" letterSpacing="1">SPECIFICATION</text>
      {[112, 124, 136, 148, 160, 172].map((y, i) => <path key={y} {...H} d={`M${92 + i * 0.4},${y} L${178 - (i % 2) * 14},${y - 7}`} />)}
      <circle {...S} cx={176} cy={182} r={9} opacity={0.7} />
    </svg>
  );
}
