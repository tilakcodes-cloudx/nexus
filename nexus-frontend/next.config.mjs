/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: false, // avoids double-mounting the Three.js scene in dev
  output: 'standalone',
};
export default nextConfig;
