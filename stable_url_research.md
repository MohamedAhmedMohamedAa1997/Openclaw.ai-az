# Stable free URL for the Muse-Claw bridge — research 2026-11-29 23:58 EET

## Hard constraint (Cloudflare docs + empirical, multiple sources)
- A Cloudflare named tunnel ONLY serves hostnames whose DNS record lives in a
  Cloudflare-managed zone IN THE SAME ACCOUNT. Docs: "The cfargotunnel.com
  subdomain only proxies traffic for DNS records in the same Cloudflare
  account." `dig <uuid>.cfargotunnel.com @8.8.8.8` returns EMPTY — the name
  only exists inside Cloudflare's proxy layer.
- A CNAME at an EXTERNAL DNS provider pointing to `<uuid>.cfargotunnel.com`
  does NOT work on the free plan (proven dead end, shellnetsecurity blog +
  localcan.com). Partial/CNAME setup (DNS elsewhere) is Business/Enterprise
  only ($200/mo).
- Consequence: a free subdomain whose DNS stays at afraid.org/DuckDNS/etc.
  CNAME'd at the tunnel CANNOT work. The domain's DNS must be ON Cloudflare
  (free plan allows adding zones; the zone's nameservers must be Cloudflare's).

## afraid.org — mostly a dead end for this
- CNAME records on public dynamic-DNS domains are ADMIN-GATED for basic
  accounts ("CNAME records on dynamic dns domains are currently restricted,
  contact an admin"). Signup + every submit need a CAPTCHA; cloud IPs flagged.
- NS records on shared subdomains were NOT tested — the one untested path:
  create subdomain (e.g. museclaw.mooo.com), add NS records pointing to the
  nameservers Cloudflare assigns when the subdomain zone is added there, then
  `cloudflared tunnel route dns` creates the CNAME inside the Cloudflare zone.
  Try it once; if NS is gated too, abandon afraid.org.

## Viable free paths (in order)
1. NS-delegated free subdomain into a Cloudflare zone: eu.org (free, full DNS,
   approval takes days/weeks) or is-a.dev (free for devs, DNS via GitHub PR,
   review hours/days; supports NS records). Then add the subdomain zone in
   Cloudflare (free), set NS at the parent, route the tunnel.
2. Tailscale Funnel (free personal use): stable public URL
   https://<machine>.<tailnet>.ts.net, HTTPS, no rotation. Needs his Tailscale
   account + phone app + the VM joined to his tailnet.
3. zrok (free tier): persistent share URLs (xxx.share.zrok.io). Needs account +
   binary; persistence of the free share URL to be verified.
4. Stopgap (current): serveo + rebuild on rotation (~12 min life). Works but
   breaks repeatedly — v1.0.3 proved it.

## NOT viable
- DuckDNS (no CNAME/NS support). ngrok free (random + interstitial).
- localhost.run free (random rotating domains). Quick tunnel trycloudflare.com
  (random, dies on restart; --hostname is ignored).
- Buying any domain (forbidden by the no-cost rule).

## Status 2026-11-29 23:58
- Cloudflare account email now Proton + Verified. Token 'Agent setup' created
  Active, in the user's phone clipboard. OWED: user pastes it into the
  capture link (device browser can't open Muse product sites).
- Once the token is in the connector: create the named tunnel with cloudflared
  CLI, then pick a domain path from the list above with the user.
