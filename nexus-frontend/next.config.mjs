/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: false, // avoids double-mounting the Three.js scene in dev
  output: 'standalone',
  // Pages that need kubectl, Prometheus, fail2ban, Docker or Terraform on the host cannot work on the pilot.
  async redirects() {
    return ['/infrastructure', '/containers', '/security', '/nodes', '/cost', '/drift']
      .map((source) => ({ source, destination: '/tenants', permanent: false }));
  },
};
export default nextConfig;
