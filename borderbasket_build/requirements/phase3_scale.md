# BorderBasket — Phase 3: Scale — Delivery Agent Layer & Fraud Prevention

## Overview
This phase introduces the Delivery Agent as a professional intermediary between Travelers and Requesters. It also builds the full chargeback prevention stack and advanced fraud ML models.

## Services to Build / Extend

### 1. Delivery Agent Service (NEW)
Professional delivery agents who inspect items and handle last-mile delivery.

Agent onboarding:
- Full KYC: government ID + selfie match
- Background check integration (Sterling/Checkr interface)
- Vehicle verification: driving licence + vehicle registration
- Mandatory training module completion tracking
- Equipment checklist: smartphone with agent app
- Insurance verification
- Rating threshold: suspend agents below 4.2 stars after 20+ deliveries

Agent sourcing tiers:
- Tier 1 cities: freelance agents (apply via platform, background checked)
- Tier 2 cities: partner courier company integration
- Major hubs: dedicated agent booth management
- Fallback: direct peer meetup if no agent available within 4 hours

Traveler handoff preferences:
- Airport Handoff (default): agent waits at arrivals, 30-min window
- Address Handoff: agent travels to Traveler's address, 2-hour slot
- Preference locked when listing trip, cannot change after order accepted
- Address stored in encrypted field, revealed to agent only 2 hours before pickup
- Address purged from agent view 1 hour after successful handoff

Full transaction flow with agent:
1. Escrow locked (item + delivery + agent fee)
2. Traveler sets handoff mode
3. System auto-assigns nearest available verified agent (notified 48h before flight)
4. Traveler marks arrival → system generates 8-digit OTP (valid 4 hours)
5. Traveler-Agent meetup (airport zone or address)
6. OTP handoff: Traveler shares verbally, Agent enters in app, cryptographic verification logged
7. Quality inspection against request photos, description, declared value
8. Accept or reject with mandatory photo evidence and written reason
9. On acceptance: Traveler payment released instantly from escrow
10. Last-mile delivery with real-time GPS tracking
11. Requester delivery confirmation: doorstep OTP or digital signature

OTP security:
- Cryptographically secure random, 8 digits
- Valid 4 hours from arrival confirmation
- Delivered via app + SMS to Traveler only
- Server-side verification, never stored in plain text
- 3 failed attempts → auto-escalate + new OTP
- Full audit log: timestamps, device fingerprint, GPS

Quality inspection protocol:
- Item identity: compare against reference photos (side-by-side in app)
- Brand/authenticity: labels, packaging, serial numbers
- Condition: photos from 4 sides + top, note damage
- Quantity verification
- Packaging adequacy check
- Declared value check

If agent rejects — Traveler's 4 options:
1. Auction: list on internal marketplace, 24-48h bidding, Requester refunded immediately
2. Second agent re-inspection: independent agent within 2-4h, $5-10 fee to platform
3. Dispute team escalation: 4-hour SLA, evidence auto-submitted
4. Renegotiate price: 12-hour window, agent photos shared with Requester

Escrow release triggers with agent layer:
- Traveler payment: released on agent OTP scan + quality accepted
- Agent delivery fee: released on Requester delivery confirmation
- Platform commission: auto-deducted at Traveler payment release
- Refund: if agent rejects AND no resolution in 48h, OR dispute rules for Requester

### 2. Chargeback Prevention Service (NEW)
Six-layer chargeback prevention system:

Layer 1 — Pre-payment fraud blocking:
- 3D Secure 2 (3DS2) on every payment (liability shift to issuer)
- Stripe Radar ML scoring (block >75 risk, flag 50-75 for review)
- Custom rules: block IP/billing country mismatch, card on 3+ accounts, >3 tx/hour
- Device fingerprinting at checkout (Fingerprint.js integration)
- Cross-reference with fraud consortium databases

Layer 2 — Evidence package automation:
- Auto-assemble evidence bundle on transaction completion:
  - KYC selfie + ID match, IP + device at payment, 3DS2 record
  - In-app delivery confirmation with timestamp and session token
  - QR handshake log (timestamp, device fingerprint, GPS)
  - GPS proximity proof (both phones within 100m)
  - Handoff photos with metadata
  - Purchase receipt (OCR-verified)
  - Full chat history with timestamps
  - ToS acceptance log
- Auto-generate PDF evidence bundle within 60 seconds of chargeback
- Auto-submit to Stripe dispute portal

Layer 3 — Delayed payouts:
- New users (first 3 tx): 7-day hold after delivery confirmation
- Established (3+ tx): 3-day hold
- Elite users: 24-hour hold
- Disputed transactions: frozen indefinitely

Layer 4 — Friendly fraud detection:
- Flag users who confirm receipt then file chargeback within 30 days
- Cross-reference with Kount/Sift/Ethoca databases
- Pattern detection: chargeback on first transaction = 90% fraud probability
- Ban + blacklist device fingerprint, card BIN, IP range

Layer 5 — UX-based prevention:
- Billing descriptor: BORDERBASKET* + item description
- Immediate email receipt + 3-day pre-departure reminder
- Clear charge amount + timing on checkout
- Prominent in-app dispute button (easier than calling bank)

Layer 6 — Third-party integration interfaces:
- Chargebacks911 integration interface
- Signifyd guarantee interface for >$500 transactions
- Ethoca (Mastercard) early alert integration
- Verifi (Visa) early alert integration

Monitoring dashboard:
- Real-time chargeback rate (target: <0.4%)
- Rate by country pair, transaction value tier
- Win rate on disputes (target: >80%)
- Friendly vs true fraud breakdown
- Alert: >0.5% in 7-day window, >1 chargeback per user, BIN in >3 chargebacks/30 days
- Weekly auto-report

### 3. Fraud Detection Service (NEW)
- Device fingerprinting: same device cannot play both Traveler and Requester roles
- IP monitoring and anomaly detection
- Transaction velocity monitoring
- AML screening for transactions >$1,000
- Suspicious pattern detection ML models
- Collusion detection: shared devices, IPs, payment methods
- Account takeover detection: 2FA on all payouts, device-based anomaly detection

## Database Additions
- Delivery agents table with KYC, vehicle, training, insurance, rating
- Agent assignments table linking agents to transactions
- Agent inspections table with photos, checklist results, accept/reject
- Auction table for rejected items
- Chargeback records table with evidence bundles
- Fraud signals table for device fingerprints, IP logs
- Payout holds table with tier-based timing
