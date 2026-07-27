import './globals.css';
import Script from 'next/script';
import AuthGate from '../components/AuthGate';

export const metadata = {
  title: 'NEXUS · ORCA 2.0',
  description: 'Self-hosted multi-tenant cloud platform',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&family=JetBrains+Mono:wght@400;500;600&display=swap"
          rel="stylesheet"
        />
      </head>
      <body>
        {/* Three.js available as window.THREE for the LightningRing */}
        <Script
          src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"
          strategy="beforeInteractive"
        />
        {/* shared SVG gradient def for the ORCA logo */}
        <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden>
          <defs>
            <linearGradient id="cv" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#22E0FF" />
              <stop offset="1" stopColor="#A855F7" />
            </linearGradient>
          </defs>
        </svg>
        <AuthGate>{children}</AuthGate>
      </body>
    </html>
  );
}
