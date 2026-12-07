// HSTS is omitted: Vercel already sends it on every response. No CSP yet: Supabase
// auth, PostHog and Next's inline scripts each need sources allowed, and a wrong
// policy fails silently in the browser.
const securityHeaders = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: {
    // Next's defaults cover the individual @radix-ui/react-* packages but not the
    // unified `radix-ui` barrel the UI primitives import from.
    optimizePackageImports: ['radix-ui'],
  },
  async headers() {
    return [{ source: '/:path*', headers: securityHeaders }];
  },
};
export default nextConfig;
