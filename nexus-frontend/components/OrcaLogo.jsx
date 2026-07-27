export default function OrcaLogo({ size = 34, glow = false }) {
  return (
    <svg
      className="orca"
      viewBox="0 0 120 120"
      style={{ width: size, height: size, filter: glow ? 'drop-shadow(0 0 22px rgba(34,224,255,.4))' : 'none' }}
    >
      <circle className="ring" cx="60" cy="58" r="50" />
      <path className="circ" d="M14 52 h10 v-8 h9" />
      <circle className="node" cx="33" cy="44" r="1.8" />
      <path className="circ" d="M106 64 h-10 v8 h-9" />
      <circle className="node" cx="87" cy="72" r="1.8" />
      <path
        className="whale"
        d="M30 82 C26 66 40 44 62 40 C74 38 86 42 96 40 L102 33 C104 31 105 34 103 37 L99 44 C96 58 84 70 70 74 C58 78 44 80 40 84 C36 88 32 90 30 82 Z"
      />
      <path className="whale" d="M60 41 L67 26 L75 43 Z" />
      <ellipse className="patch" cx="86" cy="47" rx="5" ry="3" transform="rotate(-18 86 47)" />
      <path className="wave" d="M28 92 C44 86 58 96 74 90 C86 86 94 92 100 89" />
    </svg>
  );
}
