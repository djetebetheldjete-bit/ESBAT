/**
 * TAXONOMIA DEEP, vue d'artiste. Dessin original : le véhicule n'est pas encore construit
 * (conception en phase 4, prototype physique en phase 5). Ce n'est ni une photo ni un rendu d'un engin réel.
 */

/** Repères des organes du véhicule, utilisés par la vue annotée. */
export const PARTS = [
  { key: "camera", x: 112, y: 206, label: "Caméras stéréo et éclairage", detail: "Images et mesures de taille des organismes, transmises à Multi-Sense." },
  { key: "sonar", x: 355, y: 238, label: "Sonar multifaisceaux", detail: "Relief du fond et obstacles, pour planifier les trajectoires." },
  { key: "bras", x: 150, y: 292, label: "Bras de prélèvement", detail: "Ne bouge qu’après autorisation humaine et contrôle par une sécurité indépendante." },
  { key: "adn", x: 510, y: 246, label: "Filtres d’ADN environnemental", detail: "Échantillons scellés, numérotés et suivis jusqu’au laboratoire." },
  { key: "modem", x: 560, y: 60, label: "Modem acoustique", detail: "La radio et le GPS ne passent pas sous l’eau : liaison acoustique à faible débit." },
  { key: "nav", x: 500, y: 170, label: "Navigation inertielle et loch Doppler", detail: "Position estimée en plongée, recalée en surface ou par balise acoustique." },
  { key: "lest", x: 290, y: 100, label: "Mousse de flottabilité et lest largable", detail: "En cas de panne, le lest se libère et le véhicule remonte seul." },
] as const;

export default function DeepVehicle({ annotated = false, className = "" }: { annotated?: boolean; className?: string }) {
  return (
    <svg viewBox="0 0 900 360" className={className} role="img" overflow="visible"
      aria-label="Vue d’artiste du véhicule sous-marin autonome TAXONOMIA DEEP, prototype non construit">
      <defs>
        <linearGradient id="dv-hull" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#4a5568" />
          <stop offset="0.35" stopColor="#2a3242" />
          <stop offset="1" stopColor="#0d1118" />
        </linearGradient>
        <linearGradient id="dv-orange" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ff9a66" />
          <stop offset="0.45" stopColor="#ff6a2b" />
          <stop offset="1" stopColor="#a8380c" />
        </linearGradient>
        <radialGradient id="dv-glass" cx="0.35" cy="0.35" r="0.8">
          <stop offset="0" stopColor="#e6f4ff" />
          <stop offset="0.4" stopColor="#7cc4ff" />
          <stop offset="1" stopColor="#123049" />
        </radialGradient>
        <linearGradient id="dv-beam" x1="0.6" y1="0" x2="0.3" y2="1">
          <stop offset="0" stopColor="#bfe3ff" stopOpacity="0.5" />
          <stop offset="1" stopColor="#7cc4ff" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="dv-lamp" r="0.5">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.5" stopColor="#bfe3ff" />
          <stop offset="1" stopColor="#7cc4ff" stopOpacity="0" />
        </radialGradient>
        <filter id="dv-soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="6" /></filter>
        <filter id="dv-glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.5" /></filter>
      </defs>

      {!annotated && (
        <g className="dv-beams">
          {/* Faisceaux des projecteurs vers le fond */}
          <path d="M128 222 L-150 560 L110 560 Z" fill="url(#dv-beam)" filter="url(#dv-soft)" />
          <path d="M172 226 L20 560 L290 560 Z" fill="url(#dv-beam)" opacity="0.6" filter="url(#dv-soft)" />
        </g>
      )}

      {/* Aileron supérieur et inférieur */}
      <path d="M690 116 L716 70 L758 70 L748 128 Z" fill="url(#dv-orange)" />
      <path d="M690 224 L716 270 L758 270 L748 212 Z" fill="#7a2a08" />
      {/* Cône arrière */}
      <path d="M672 112 L760 138 Q772 170 760 202 L672 228 Z" fill="url(#dv-hull)" />
      {/* Tuyère et hélice */}
      <ellipse cx="790" cy="170" rx="20" ry="46" fill="#0d1118" stroke="#4a5568" strokeWidth="3" />
      <g className="dv-prop" style={{ transformOrigin: "790px 170px" }}>
        <path d="M790 170 L784 132 L796 132 Z M790 170 L784 208 L796 208 Z" fill="#8d98ab" />
      </g>
      <rect x="758" y="164" width="34" height="12" rx="3" fill="#2a3242" />

      {/* Coque principale */}
      <rect x="180" y="112" width="512" height="116" rx="14" fill="url(#dv-hull)" />
      {/* Selle de flottabilité (orange, repérable en surface) */}
      <path d="M232 112 Q240 88 272 88 L612 88 Q646 88 652 112 Z" fill="url(#dv-orange)" />
      <path d="M272 88 L612 88" stroke="#ffc2a3" strokeWidth="1.5" opacity="0.7" />
      <text x="442" y="106" textAnchor="middle" fontFamily="Archivo, sans-serif" fontWeight="600" fontSize="12"
        letterSpacing="2.5" fill="#1a0b04">TAXONOMIA DEEP</text>
      {/* Lumière venue de la surface sur le dessus de la coque */}
      <path d="M200 114 L680 114" stroke="#9fd6ff" strokeWidth="2" opacity="0.35" />
      {/* Reflet et lignes de panneaux */}
      <rect x="190" y="118" width="490" height="8" rx="4" fill="#ffffff" opacity="0.07" />
      {[300, 410, 560].map((x) => <line key={x} x1={x} y1="114" x2={x} y2="226" stroke="#0a0d13" strokeWidth="1.5" opacity="0.7" />)}
      {/* Tunnels des propulseurs transversaux */}
      {[250, 630].map((x) => (
        <g key={x}>
          <circle cx={x} cy="170" r="17" fill="#07090d" stroke="#3a4456" strokeWidth="2" />
          <path d={`M${x - 12} 170 H${x + 12} M${x} 158 V182`} stroke="#3a4456" strokeWidth="1.5" />
        </g>
      ))}

      {/* Carénage avant */}
      <path d="M200 112 C130 112 64 136 60 170 C64 204 130 228 200 228 Z" fill="url(#dv-orange)" />
      <path d="M190 118 C140 120 92 136 76 158" stroke="#ffd2bb" strokeWidth="2" fill="none" opacity="0.55" />
      {/* Dôme caméra et projecteurs */}
      <circle cx="112" cy="204" r="15" fill="url(#dv-glass)" stroke="#1b2433" strokeWidth="2" />
      <circle cx="107" cy="199" r="4" fill="#ffffff" opacity="0.8" />
      {[[136, 220], [176, 225]].map(([x, y]) => (
        <g key={x}>
          <rect x={x - 9} y={y - 5} width="18" height="10" rx="4" fill="#1b2433" />
          {!annotated && <circle cx={x} cy={y} r="14" fill="url(#dv-lamp)" filter="url(#dv-glow)" className="dv-lamp" />}
          <rect x={x - 6} y={y - 3} width="12" height="6" rx="3" fill="#e6f4ff" />
        </g>
      ))}

      {/* Sonar ventral */}
      <rect x="326" y="228" width="58" height="11" rx="4" fill="#1b2433" stroke="#4a5568" />
      {/* Carrousel d'échantillons ADN */}
      {Array.from({ length: 8 }, (_, i) => 432 + i * 22).map((x) => (
        <g key={x}>
          <rect x={x} y="228" width="14" height="24" rx="3" fill="#1b2433" stroke="#3a4456" />
          <rect x={x + 2} y="246" width="10" height="5" rx="1.5" fill="#7cc4ff" opacity="0.85" />
        </g>
      ))}
      {/* Bras de prélèvement */}
      <g stroke="#a9b4c5" strokeWidth="9" strokeLinecap="round" fill="none">
        <path d="M214 232 L188 280 L136 296" />
      </g>
      <g fill="#4a5568">
        <circle cx="214" cy="232" r="8" />
        <circle cx="188" cy="280" r="7" />
      </g>
      <path d="M136 296 L116 286 M136 296 L114 304" stroke="#ff6a2b" strokeWidth="5" strokeLinecap="round" />

      {/* Mât, modem acoustique et feu à éclats */}
      <path d="M556 88 L560 52" stroke="#a9b4c5" strokeWidth="5" strokeLinecap="round" />
      <rect x="550" y="46" width="20" height="12" rx="4" fill="#2a3242" stroke="#4a5568" />
      {!annotated && <circle cx="560" cy="42" r="4" fill="#ff6a2b" className="dv-strobe" />}

      {annotated && PARTS.map((p, i) => (
        <g key={p.key}>
          <circle cx={p.x} cy={p.y} r="13" fill="#0a0d13" stroke="#7cc4ff" strokeWidth="2" />
          <text x={p.x} y={p.y + 4.5} textAnchor="middle" fontSize="13" fontWeight="600" fill="#eef2f7"
            fontFamily="IBM Plex Sans, sans-serif">{i + 1}</text>
        </g>
      ))}
    </svg>
  );
}

/** Organisme bioluminescent générique éclairé par les projecteurs (aucune espèce réelle représentée). */
export function Medusa({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 120 200" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="md-bell" cx="0.5" cy="0.35" r="0.7">
          <stop offset="0" stopColor="#e6f4ff" stopOpacity="0.9" />
          <stop offset="0.6" stopColor="#7cc4ff" stopOpacity="0.35" />
          <stop offset="1" stopColor="#7cc4ff" stopOpacity="0.05" />
        </radialGradient>
        <filter id="md-glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" /></filter>
      </defs>
      <ellipse cx="60" cy="48" rx="46" ry="34" fill="#7cc4ff" opacity="0.18" filter="url(#md-glow)" />
      <path d="M16 56 C16 22 104 22 104 56 C92 62 28 62 16 56 Z" fill="url(#md-bell)" />
      {[28, 44, 60, 76, 92].map((x, i) => (
        <path key={x} d={`M${x} 58 C${x - 8} ${90 + i * 4} ${x + 10} ${120 + i * 6} ${x - 2} ${170 + (i % 2) * 18}`}
          stroke="#bfe3ff" strokeOpacity="0.55" strokeWidth="1.4" fill="none" />
      ))}
    </svg>
  );
}
